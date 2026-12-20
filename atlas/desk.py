"""Atlas and the person at the computer (device ideas 27, 54, 60, 88, 113, 125).

- Presence (A54): whether you are at the desk, from how long the keyboard and mouse have been idle (no camera).
  Spoken alerts wait while you are away; when you come back Atlas tells you what you missed.
- You take over (A125, A113): while Atlas types or clicks, moving the mouse yourself stops it at once. Atlas then
  waits for you and keeps a note of where it was, so you can tell it what you did differently.
- Notifications (27): read the notifications Windows showed you recently, from its own notification store, read
  only. Other apps wrote them, so their text reaches the AI marked untrusted.
- Graphics card (A88): which card you have, its memory, and whether the local brain runs on it.
- Clean audio (A60): a noisy recording is cleaned (rumble, hiss and hum filtered) before offline transcription.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult

AWAY_AFTER = 300  # seconds without keyboard or mouse: away


# ---------------------------------------------------------------- presence
def idle_seconds() -> float | None:
    """Seconds since the last keyboard or mouse input (Windows), or None where Atlas cannot tell."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    return max(0.0, (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000.0)


class Presence:
    def __init__(self, idle: Callable[[], float | None] = idle_seconds):
        self.idle = idle
        self.missed: list[dict[str, Any]] = []
        self.was_away = False

    def away(self) -> bool:
        i = self.idle()
        return i is not None and i >= AWAY_AFTER

    def hold(self, alert: dict[str, Any]) -> None:
        self.missed.append(alert)
        self.missed = self.missed[-50:]

    def state(self) -> dict[str, Any]:
        """Present or away; on the first check after coming back, what was missed meanwhile."""
        i = self.idle()
        away = i is not None and i >= AWAY_AFTER
        back: list[dict[str, Any]] = []
        if not away and self.was_away:
            back, self.missed = self.missed, []
        self.was_away = away
        return {"idle_seconds": None if i is None else round(i), "present": not away, "known": i is not None,
                "while_away": back}


# ---------------------------------------------------------------- you take over
def cursor() -> tuple[int, int] | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    pt = wintypes.POINT()
    return (pt.x, pt.y) if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)) else None


class Takeover:
    """Notices the user moving the mouse while Atlas controls the computer, and pauses control."""

    MOVE = 25  # pixels: less is a shaky hand or a high-DPI rounding
    PAUSE = 60  # seconds Atlas keeps its hands off after you took over

    def __init__(self, where: Callable[[], tuple[int, int] | None] = cursor):
        self.where = where
        self.last: tuple[int, int] | None = None
        self.at = 0.0
        self.paused_until = 0.0
        self.notes: list[dict[str, Any]] = []

    def placed(self, x: int | None = None, y: int | None = None) -> None:
        """Atlas just moved the mouse or typed: remember where the pointer is now."""
        self.last = (x, y) if x is not None and y is not None else self.where()
        self.at = time.time()

    def check(self, doing: str) -> None:
        now = time.time()
        if now < self.paused_until:
            raise ToolError(f"You took over a moment ago, so Atlas keeps its hands off for {int(self.paused_until - now)} "
                            "more seconds. Say 'go on' when you want Atlas to continue.")
        here = self.where()
        if self.last and here and now - self.at < 600 and \
                max(abs(here[0] - self.last[0]), abs(here[1] - self.last[1])) > self.MOVE:
            self.paused_until = now + self.PAUSE
            self.notes.append({"at": now, "doing": doing})
            self.notes = self.notes[-20:]
            self.last = None
            raise ToolError("You moved the mouse, so Atlas stopped controlling the computer and is waiting for you. "
                            "When you are done, say 'go on'; tell Atlas what you did differently and it will remember.")

    def resume(self) -> None:
        self.paused_until, self.last = 0.0, None


TAKEOVER = Takeover()


# ---------------------------------------------------------------- notifications
def notifications_db() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Notifications" / "wpndatabase.db"


def _filetime(v: Any) -> datetime | None:
    try:
        return datetime(1601, 1, 1, tzinfo=timezone.utc).fromtimestamp((int(v) - 116444736000000000) / 1e7, timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def read_notifications(db: Path | None = None, hours: float = 24, limit: int = 30) -> list[dict[str, Any]]:
    """Recent toast notifications from Windows's own store (a read-only copy is read, so nothing is changed)."""
    db = db or notifications_db()
    if not db.exists():
        raise ToolError("Windows's notification store was not found on this computer.")
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "n.db"
        shutil.copy2(db, copy)
        for extra in ("-wal", "-shm"):
            if Path(str(db) + extra).exists():
                shutil.copy2(str(db) + extra, str(copy) + extra)
        con = sqlite3.connect(f"file:{copy}?mode=ro", uri=True)
        try:
            rows = con.execute("SELECT n.Payload, n.ArrivalTime, h.PrimaryId FROM Notification n LEFT JOIN "
                               "NotificationHandler h ON h.RecordId = n.HandlerId WHERE n.Type = 'toast' "
                               "ORDER BY n.ArrivalTime DESC LIMIT 500").fetchall()
        except sqlite3.DatabaseError as exc:
            raise ToolError(f"Windows's notification store could not be read: {exc}") from exc
        finally:
            con.close()
    cutoff = datetime.now(timezone.utc).timestamp() - hours * 3600
    out = []
    for payload, arrived, app in rows:
        when = _filetime(arrived)
        if when and when.timestamp() < cutoff:
            continue
        try:
            xml = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else str(payload)
            texts = [t.text.strip() for t in ET.fromstring(xml).iter("text") if t.text and t.text.strip()]
        except ET.ParseError:
            continue
        if not texts:
            continue
        name = re.sub(r"^.*[!\\]", "", str(app or "?"))
        name = re.sub(r"\.exe$|_[a-z0-9]{13}$", "", name, flags=re.I)
        out.append({"app": name[:60], "title": texts[0][:200], "text": " ".join(texts[1:])[:500],
                    "at": when.astimezone().strftime("%Y-%m-%d %H:%M") if when else ""})
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------- graphics card
def gpus(run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    try:
        r = run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=10)
        for line in (r.stdout or "").splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 3 and parts[1].isdigit():
                found.append({"name": parts[0], "memory_gb": round(int(parts[1]) / 1024, 1),
                              "used_gb": round(int(parts[2]) / 1024, 1) if parts[2].isdigit() else None,
                              "driver": parts[3] if len(parts) > 3 else "", "kind": "NVIDIA"})
    except (OSError, subprocess.SubprocessError):
        pass
    if found or sys.platform != "win32":
        return found
    try:
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM | ConvertTo-Json"],
                capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = json.loads(r.stdout or "[]")
        for g in data if isinstance(data, list) else [data]:
            ram = g.get("AdapterRAM") or 0
            found.append({"name": g.get("Name", "?"), "memory_gb": round(ram / 2**30, 1) if ram else None,
                          "kind": "other"})
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return found


def model_fit(memory_gb: float | None) -> str:
    if not memory_gb:
        return "llama3.2 (3B) runs on the processor; bigger models will be slow."
    if memory_gb >= 22:
        return "Up to about 30B models (for example qwen2.5:32b at 4-bit) fit in its memory."
    if memory_gb >= 11:
        return "Up to about 14B models (for example qwen2.5:14b) fit in its memory."
    if memory_gb >= 7:
        return "Up to about 8B models (for example llama3.1:8b) fit in its memory."
    if memory_gb >= 3.5:
        return "Small models such as llama3.2 (3B) fit in its memory."
    return "Its memory is small: the processor may be about as fast."


# ---------------------------------------------------------------- clean audio
CLEAN_FILTER = "highpass=f=90,lowpass=f=7600,afftdn=nf=-25,dynaudnorm=f=200"


def clean_audio(src: Path, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> Path:
    """A cleaned copy of a recording (PCM WAV, 16 kHz mono) next to it: rumble, hiss and hum filtered, level evened."""
    from .video import ffmpeg

    exe = ffmpeg()
    out = src.with_name(src.stem + " (clean).wav")
    r = run([exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-af", CLEAN_FILTER, "-ac", "1",
             "-ar", "16000", "-c:a", "pcm_s16le", str(out)], capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not out.exists():
        raise ToolError("The recording could not be cleaned: " + (r.stderr or "").strip()[-200:])
    return out


# ---------------------------------------------------------------- tools
def build_desk_tools(presence: Presence, takeover: Takeover,
                     ollama_ps: Callable[[], Awaitable[list[dict[str, Any]]]],
                     remember: Callable[[str], Any] = lambda text: None) -> dict[str, Tool]:
    def _obj(props: dict[str, Any]) -> dict[str, Any]:
        return {"type": "object", "properties": props}

    async def at_desk(a):
        st = presence.state()
        if not st["known"]:
            return ToolResult(True, "Atlas cannot tell on this computer whether you are at the desk.", st)
        mins = st["idle_seconds"] // 60
        return ToolResult(True, ("You are at the desk" if st["present"] else f"You seem to be away (no keyboard or mouse "
                                 f"for {mins} minutes)") + ".", st)

    async def notes(a):
        import asyncio

        items = await asyncio.to_thread(read_notifications, None, float(a.get("hours") or 24), int(a.get("limit") or 30))
        if not items:
            return ToolResult(True, "No notifications in that time.", {"items": []})
        text = "\n".join(f"{n['at']} {n['app']}: {n['title']}" + (f" — {n['text']}" if n["text"] else "") for n in items)
        return ToolResult(True, f"{len(items)} notifications:\n" + wrap_untrusted("Windows notifications", text).render(),
                          {"items": items})

    async def gpu(a):
        import asyncio

        cards = await asyncio.to_thread(gpus)
        running = []
        try:
            running = await ollama_ps()
        except Exception:  # noqa: BLE001 - the local brain may be off
            running = []
        lines = [f"{c['name']}" + (f", {c['memory_gb']} GB" if c.get("memory_gb") else "") for c in cards] or \
            ["No graphics card Atlas can use was found (the local brain runs on the processor)."]
        for m in running:
            vram, size = m.get("size_vram") or 0, m.get("size") or 0
            share = f"{round(100 * vram / size)}% on the graphics card" if size else "on the processor"
            lines.append(f"Local brain {m.get('name', '?')}: {share}.")
        best = max((c.get("memory_gb") or 0 for c in cards), default=0)
        lines.append(model_fit(best))
        return ToolResult(True, "\n".join(lines), {"cards": cards, "running": running})

    async def resume(a):
        takeover.resume()
        lesson = " ".join(str(a.get("what_you_did") or "").split())[:500]
        if lesson:  # learn when you take over (A113): what the user did differently is kept, visibly, in memory
            doing = takeover.notes[-1]["doing"] if takeover.notes else "controlling the computer"
            remember(f"When Atlas was {doing}, the user took over and did this instead: {lesson}")
            return ToolResult(True, "Atlas may control the computer again, and remembers what you did differently.")
        return ToolResult(True, "Atlas may control the computer again.")

    return {
        "at_desk": Tool("at_desk", "Whether the user is at the computer now (from keyboard and mouse activity).",
                        _obj({}), lambda a: Risk.READ, at_desk),
        "notifications_read": Tool("notifications_read", "Read the notifications Windows showed the user recently "
                                   "(messages, mail, calendar...).", _obj({"hours": {"type": "number"},
                                                                          "limit": {"type": "number"}}),
                                   lambda a: Risk.PERSONAL, notes),
        "gpu_status": Tool("gpu_status", "Show the graphics card, its memory, whether the local brain runs on it, and "
                           "which model sizes fit.", _obj({}), lambda a: Risk.READ, gpu),
        "control_resume": Tool("control_resume", "Let Atlas control the computer again after the user took over the "
                               "mouse ('go on'). If they said what they did differently, pass it as what_you_did.",
                               _obj({"what_you_did": {"type": "string"}}), lambda a: Risk.READ, resume),
    }
