"""Audiobooks and read-aloud scripts, made with the free voices built into Windows (offline, no paid service).

- A book or document becomes one WAV file per chapter (chapters start at "# " headings or "Chapter ..." lines).
- A script ("NAME: words" lines) is read with a cast of voices: each character gets their own installed voice, the
  narrator another, joined into one file.

The text is written to a file and the voice settings passed as environment variables, never pasted into the command.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import wave
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import builtin
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj, yes

_PS_SPEAK = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($env:ATLAS_TTS_VOICE) { $s.SelectVoice($env:ATLAS_TTS_VOICE) }
$s.Rate = [int]$env:ATLAS_TTS_RATE
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$s.SetOutputToWaveFile($env:ATLAS_TTS_OUT, $fmt)
$t = [IO.File]::ReadAllText($env:ATLAS_TTS_TEXT, [Text.Encoding]::UTF8)
if ($t.StartsWith('<speak')) {  # expressive reading: pauses, livelier dialogue and questions, in the voice's language
  $s.SpeakSsml($t.Replace('xml:lang="en-US"', 'xml:lang="' + $s.Voice.Culture.Name + '"'))
} else { $s.Speak($t) }
$s.Dispose()
"""
_PS_VOICES = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name }
"""


def _powershell(script: str, env: dict[str, str], timeout: float = 900) -> str:
    if sys.platform != "win32":
        raise ToolError("Making audio files uses the voices built into Windows, so it works on Windows only.")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, timeout=timeout, env={**os.environ, **env},
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise ToolError("The Windows voice could not make the audio: " + (r.stderr or r.stdout).strip()[-300:])
    return r.stdout


def windows_voices() -> list[str]:
    return [v.strip() for v in _powershell(_PS_VOICES, {}, 60).splitlines() if v.strip()]


def synthesize(text: str, out: Path, voice: str = "", rate: int = 0) -> None:
    """One WAV file of the text, in a Windows voice."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(text)
        src = f.name
    try:
        _powershell(_PS_SPEAK, {"ATLAS_TTS_TEXT": src, "ATLAS_TTS_OUT": str(out), "ATLAS_TTS_VOICE": voice,
                                "ATLAS_TTS_RATE": str(max(-10, min(int(rate), 10)))})
    finally:
        os.unlink(src)


def expressive(text: str) -> str:
    """The text as SSML for the Windows voices, read more like a person would: a pause between paragraphs and at
    an ellipsis or dash, dialogue in quotes a little higher and quicker, exclamations louder and higher, questions
    a little higher, *words* and _words_ stressed."""
    from xml.sax.saxutils import escape

    def sentence(t: str) -> str:
        t = t.strip()
        if not t:
            return ""
        x = escape(t)  # quotes first: the tags added after them have quote marks of their own
        x = re.sub(r"[“\"]([^”\"]{1,400})[”\"]", r'<prosody pitch="high" rate="medium">\1</prosody>', x)
        x = re.sub(r"(?:\*|_)(\w[^*_<>]{0,60}?)(?:\*|_)", r'<emphasis level="strong">\1</emphasis>', x)
        x = re.sub(r"\s*(?:\.\.\.|…)\s*", ' <break time="500ms"/> ', x)
        x = re.sub(r"\s+[—–]\s+|—", ' <break time="250ms"/> ', x)
        if t.endswith("!"):
            return f'<prosody pitch="high" volume="loud">{x}</prosody>'
        if t.endswith("?"):
            return f'<prosody pitch="high">{x}</prosody>'
        return x

    paras = [q for q in re.split(r"\n\s*\n", text.replace("\r\n", "\n")) if q.strip()]
    body = '\n<break time="700ms"/>\n'.join(
        " ".join(sentence(x) for x in re.split(r"(?<=[.!?])\s+(?=[\"“A-Z0-9])", " ".join(q.split()))) for q in paras)
    return f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">{body}</speak>'


def chapters(text: str) -> list[tuple[str, str]]:
    """(title, text) for each chapter; the whole text as one when there are no headings."""
    parts: list[tuple[str, list[str]]] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        m = re.match(r"^(?:#{1,2}\s+(.+)|((?:chapter|part)\s+[\w-]+.{0,80}))$", line.strip(), re.I)
        if m:
            parts.append(((m.group(1) or m.group(2)).strip(), []))
        else:
            if not parts:
                parts.append(("Opening", []))
            parts[-1][1].append(line)
    out = [(t, "\n".join(body).strip()) for t, body in parts]
    return [(t, b) for t, b in out if b] or [("Book", text.strip())]


def script_lines(text: str) -> list[tuple[str, str]]:
    """(speaker, words) for a script: 'NAME: words' lines; other lines belong to the narrator."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([A-Z][\w .'-]{0,30}?)\s*(?:\([^)]*\))?\s*:\s*(.+)$", line)
        out.append((m.group(1).strip().upper(), m.group(2).strip()) if m else ("NARRATOR", line))
    return out


def cast(speakers: list[str], voices: list[str]) -> dict[str, str]:
    """A different voice for each character (taking turns when there are more characters than voices)."""
    if not voices:
        return {}
    order = [s for s in dict.fromkeys(speakers) if s != "NARRATOR"]
    out = {"NARRATOR": voices[0]}
    # characters should sound different from each other first; sharing the narrator's voice matters less
    rest = (voices[1:] or voices) if len(order) < len(voices) else voices[1:] + voices[:1]
    for i, sp in enumerate(order):
        out[sp] = rest[i % len(rest)]
    return out


def join_wavs(parts: list[Path], out: Path) -> float:
    """One WAV from several with the same format; returns the length in seconds."""
    with wave.open(str(parts[0]), "rb") as first:
        params = first.getparams()
    frames = 0
    with wave.open(str(out), "wb") as w:
        w.setparams(params)
        for p in parts:
            with wave.open(str(p), "rb") as r:
                data = r.readframes(r.getnframes())
                frames += r.getnframes()
                w.writeframes(data)
    return frames / params.framerate


def seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as r:
        return r.getnframes() / r.getframerate()


def build_audio_tools(speak: Callable[[str, Path, str, int], None] = synthesize,
                      voices: Callable[[], list[str]] = windows_voices) -> dict[str, Tool]:
    s = {"type": "string"}

    def _read(a) -> tuple[str, str]:
        src = str(a.get("source") or "").strip()
        if src:
            from .productivity import read_document

            return read_document(src, 2_000_000), Path(src).stem
        return str(a.get("text") or ""), str(a.get("title") or "reading")

    async def book(a):
        import asyncio

        text, label = _read(a)
        if len(text.split()) < 5:
            raise ToolError("Give the book's text, or the name of a document in Atlas's folder.")
        title = re.sub(r"[^\w -]", "", str(a.get("title") or label))[:60].strip() or "Audiobook"
        folder = builtin.inside(f"Studio/Audiobooks/{title}")
        folder.mkdir(parents=True, exist_ok=True)
        made, total = [], 0.0
        for n, (name, body) in enumerate(chapters(text), 1):
            safe = re.sub(r"[^\w -]", "", name)[:50].strip() or "Chapter"
            f = folder / f"{n:02d} {safe}.wav"
            words = f"{name}.\n\n{body}"
            await asyncio.to_thread(speak, words if yes(a.get("plain")) else expressive(words), f, str(a.get("voice") or ""),
                                    int(a.get("rate") or 0))
            total += seconds(f)
            made.append(f.name)
        return ToolResult(True, f"Saved {len(made)} chapter file(s) in Studio/Audiobooks/{title} "
                          f"({int(total // 60)} min {int(total % 60)} s in all): {', '.join(made)}.")

    async def script(a):
        import asyncio

        text, label = _read(a)
        lines = script_lines(text)
        if not lines:
            raise ToolError("Give the script: lines like 'ANA: Hello' (other lines are the narrator).")
        roles = cast([sp for sp, _ in lines], await asyncio.to_thread(voices))
        title = re.sub(r"[^\w -]", "", str(a.get("title") or label))[:60].strip() or "Script"
        out = builtin.inside(f"Studio/Audiobooks/{datetime.now():%Y-%m-%d} {title}.wav")
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            parts = []
            for i, (sp, words) in enumerate(lines):
                p = Path(tmp) / f"{i:04d}.wav"
                await asyncio.to_thread(speak, words if yes(a.get("plain")) else expressive(words), p, roles.get(sp, ""),
                                        int(a.get("rate") or 0))
                parts.append(p)
            total = join_wavs(parts, out)
        who = "; ".join(f"{sp.title()}: {v}" for sp, v in roles.items()) or "the default voice"
        return ToolResult(True, f"Saved as Studio/Audiobooks/{out.name} ({int(total)} s). The cast: {who}.")

    async def lst(a):
        import asyncio

        vs = await asyncio.to_thread(voices)
        return ToolResult(True, "Windows voices on this computer: " + (", ".join(vs) or "none found") + ".")

    text_or_file = {"text": s, "source": {"type": "string", "description": "a document in Atlas's folder"}, "title": s}
    return {
        "audiobook_make": Tool("audiobook_make", "Turn a book or document into audio files (one WAV per chapter) with "
                               "the free Windows voices, offline, read expressively (plain: true for a flat reading).",
                               _obj({**text_or_file, "voice": s, "rate": {"type": "integer"},
                                     "plain": {"type": "boolean"}}, []),
                               lambda a: Risk.WRITE, book),
        "script_read": Tool("script_read", "Read a script aloud into one audio file with a cast of voices: each "
                            "character ('NAME: words' lines) gets their own Windows voice, the narrator another.",
                            _obj({**text_or_file, "rate": {"type": "integer"}, "plain": {"type": "boolean"}}, []),
                            lambda a: Risk.WRITE, script),
        "voices_list": Tool("voices_list", "The Windows voices on this computer.", _obj({}, []), lambda a: Risk.READ, lst),
    }
