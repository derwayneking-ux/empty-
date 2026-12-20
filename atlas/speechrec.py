"""Caribbean voice recordings, with consent: a small tool for recording how people really speak (Jamaican,
Trinidadian, Bajan, Guyanese, Kreyòl and more), so speech recognition can be tested and improved for Caribbean
voices.

Consent comes first. Each speaker reads what the recordings are for, where they are kept and that they can be
deleted, and agrees before anything is recorded; the consent (name typed as a signature, date, what they agreed to)
is kept with their recordings. Recordings stay on this computer: nothing is uploaded. An export includes only the
speakers who agreed to sharing, and the person running Atlas decides where it goes. A speaker can be deleted at any
time, consent and recordings together. Children are recorded only with a parent or guardian's consent.
"""

from __future__ import annotations

import base64
import binascii
import csv
import io
import json
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

from .config import write_private
from .tools import ToolError

CONSENT_VERSION = "1"
CONSENT_TEXT = (
    "These recordings are for testing and improving how well speech recognition understands Caribbean voices. "
    "They are kept only on this computer, in Atlas's folder. Nothing is uploaded. You can stop at any time, and you "
    "can ask for your recordings and this consent to be deleted at any time. If you also agree to sharing, your "
    "recordings may be included in an export that the person running Atlas shares for speech research; your typed "
    "name is never part of an export.")
VARIETIES = ["Jamaican (Patois)", "Trinidadian", "Tobagonian", "Bajan", "Guyanese (Creolese)", "Belizean (Kriol)",
             "Bahamian", "Vincentian", "Grenadian", "Lucian (English / Kwéyòl)", "Antiguan", "Kittitian / Nevisian",
             "Dominican (English / Kwéyòl)", "Montserratian", "Caymanian", "Virgin Islands", "Haitian (Kreyòl)",
             "Surinamese (Sranan)", "Other Caribbean"]
AGES = ["under 18", "18-29", "30-44", "45-59", "60+"]
PROMPTS = [
    {"id": "p01", "text": "Good morning, Atlas. What is the weather like today?"},
    {"id": "p02", "text": "Remind me to call my mother at six o'clock this evening."},
    {"id": "p03", "text": "Set a timer for fifteen minutes."},
    {"id": "p04", "text": "How much is one hundred and twenty US dollars in Jamaican dollars?"},
    {"id": "p05", "text": "Play some soca music."},
    {"id": "p06", "text": "Send a message to Marcia: I reach home already."},
    {"id": "p07", "text": "What time the bank open tomorrow?"},
    {"id": "p08", "text": "Read me the news, please."},
    {"id": "p09", "text": "My phone number is eight seven six, five five five, zero one two three."},
    {"id": "p10", "text": "Wi a go a di market Saturday morning."},
    {"id": "p11", "text": "Atlas, save this file and close the window."},
    {"id": "p12", "text": "The hurricane season start in June and done in November."},
    {"id": "p13", "text": "Tell me how to get from Port of Spain to San Fernando."},
    {"id": "p14", "text": "Put pepper sauce, bread and saltfish on the shopping list."},
    {"id": "p15", "text": "Free speech: say anything you like, the way you normally talk, for about ten seconds."},
]
MAX_AUDIO = 15 * 1024 * 1024
AUDIO_TYPES = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/wav": ".wav", "audio/x-wav": ".wav"}


class SpeechRecordings:
    def __init__(self, folder: Path):
        self.folder = folder

    def _speaker_dir(self, sid: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{12}", sid or ""):
            raise KeyError(sid)
        return self.folder / sid

    def _meta(self, sid: str) -> dict[str, Any]:
        try:
            return json.loads((self._speaker_dir(sid) / "speaker.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise KeyError(sid) from exc

    def _save_meta(self, m: dict[str, Any]) -> None:
        d = self._speaker_dir(m["id"])
        d.mkdir(parents=True, exist_ok=True)
        write_private(d / "speaker.json", json.dumps(m, indent=1, ensure_ascii=False))

    def speakers(self) -> list[dict[str, Any]]:
        out = []
        if self.folder.is_dir():
            for d in sorted(self.folder.iterdir()):
                try:
                    m = self._meta(d.name)
                except KeyError:
                    continue
                out.append({k: m[k] for k in ("id", "label", "variety", "place", "age", "share", "created")}
                           | {"recorded": len(m["recordings"]), "of": len(PROMPTS)})
        return out

    def consent(self, signature: str, label: str, variety: str, place: str, age: str, agree: bool, share: bool,
                guardian: str = "") -> dict[str, Any]:
        signature = " ".join(str(signature).split())[:80]
        if not agree:
            raise ToolError("Nothing is recorded without consent.")
        if len(signature) < 2:
            raise ToolError("Type your name as your signature to agree.")
        if variety not in VARIETIES:
            raise ToolError("Choose how you speak from the list (or Other Caribbean).")
        if age not in AGES:
            raise ToolError("Choose an age range.")
        guardian = " ".join(str(guardian).split())[:80]
        if age == "under 18" and len(guardian) < 2:
            raise ToolError("For someone under 18, a parent or guardian types their name to consent.")
        m = {"id": uuid.uuid4().hex[:12], "label": " ".join(str(label).split())[:40] or "Speaker",
             "variety": variety, "place": " ".join(str(place).split())[:60], "age": age, "share": bool(share),
             "created": time.time(), "recordings": {},
             "consent": {"version": CONSENT_VERSION, "text": CONSENT_TEXT, "signature": signature,
                         "guardian": guardian, "agreed_at": time.strftime("%Y-%m-%d %H:%M:%S %z"),
                         "share": bool(share)}}
        self._save_meta(m)
        return {k: m[k] for k in ("id", "label", "variety", "place", "age", "share")}

    def record(self, sid: str, prompt_id: str, mime: str, data_b64: str, said: str = "", seconds: float = 0) -> dict[str, Any]:
        m = self._meta(sid)
        prompt = next((p for p in PROMPTS if p["id"] == prompt_id), None)
        if prompt is None:
            raise ToolError("Unknown sentence.")
        ext = AUDIO_TYPES.get(mime.split(";")[0].strip().lower())
        if not ext:
            raise ToolError("That recording format is not supported.")
        try:
            raw = base64.b64decode(data_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ToolError("The recording did not arrive whole.") from exc
        if not 200 < len(raw) <= MAX_AUDIO:
            raise ToolError("That recording is empty or too long.")
        d = self._speaker_dir(sid)
        for old in d.glob(f"{prompt_id}.*"):
            if old.suffix != ".json":
                old.unlink()
        (d / f"{prompt_id}{ext}").write_bytes(raw)
        m["recordings"][prompt_id] = {"file": f"{prompt_id}{ext}", "prompt": prompt["text"],
                                      "said": " ".join(str(said).split())[:500], "seconds": round(float(seconds or 0), 1),
                                      "at": time.time()}
        self._save_meta(m)
        return m["recordings"][prompt_id]

    def detail(self, sid: str) -> dict[str, Any]:
        m = self._meta(sid)
        return {k: v for k, v in m.items() if k != "consent"} | {"consent": {k: m["consent"][k] for k in ("agreed_at", "share", "version")}}

    def audio(self, sid: str, prompt_id: str) -> Path:
        m = self._meta(sid)
        rec = m["recordings"].get(prompt_id)
        if not rec:
            raise KeyError(prompt_id)
        return self._speaker_dir(sid) / rec["file"]

    def delete(self, sid: str) -> None:
        d = self._speaker_dir(sid)
        self._meta(sid)
        shutil.rmtree(d)

    def export(self) -> tuple[bytes, int]:
        """A zip of the speakers who agreed to sharing: audio, a metadata CSV (no names) and the consent wording."""
        buf = io.BytesIO()
        n = 0
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            rows = io.StringIO()
            w = csv.writer(rows)
            w.writerow(["speaker", "variety", "place", "age", "prompt_id", "prompt", "said_as_heard", "seconds", "file"])
            for s in self.speakers():
                if not s["share"]:
                    continue
                m = self._meta(s["id"])
                n += 1
                for pid, r in sorted(m["recordings"].items()):
                    arc = f"audio/{s['id']}/{r['file']}"
                    z.write(self._speaker_dir(s["id"]) / r["file"], arc)
                    w.writerow([s["id"], m["variety"], m["place"], m["age"], pid, r["prompt"], r["said"], r["seconds"], arc])
            z.writestr("metadata.csv", rows.getvalue())
            z.writestr("CONSENT.txt", f"Every speaker in this export agreed to this (version {CONSENT_VERSION}), and to "
                       f"sharing:\n\n{CONSENT_TEXT}\n\nSigned consent records stay on the recording computer.\n")
        return buf.getvalue(), n
