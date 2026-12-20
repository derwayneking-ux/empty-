"""Offline speech-to-text with the speech recogniser built into Windows (no internet, nothing sent anywhere).

It reads a WAV recording and returns the words. Accuracy is below the online recognisers, especially for accents
the Windows recogniser was not trained on, but it works with no connection and keeps everything on the computer.
It needs Windows' English speech recogniser (Settings, Time & language, Speech).
"""

from __future__ import annotations

import os
import subprocess
import sys
import wave
from pathlib import Path

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$culture = [Globalization.CultureInfo]$env:ATLAS_STT_LANG
$r = $null
foreach ($info in [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()) {
  if ($info.Culture.Name -eq $culture.Name) { $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine($info); break }
}
if ($r -eq $null) {
  $all = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
  if ($all.Count -eq 0) { Write-Output 'ATLAS_NO_RECOGNIZER'; exit 0 }
  $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine($all[0])
}
$r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
$r.SetInputToWaveFile($env:ATLAS_STT_IN)
$parts = @()
while ($true) {
  $offset = $r.RecognizerAudioPosition.TotalSeconds  # where this listening began in the recording
  $res = $r.Recognize(); if ($res -eq $null) { break }
  $parts += $res.Text
  if ($env:ATLAS_STT_CUES) {
    $a = $res.Audio
    $start = $offset + $a.AudioPosition.TotalSeconds
    Write-Output ('ATLAS_CUE:' + $start.ToString([Globalization.CultureInfo]::InvariantCulture) + '|' +
                  $a.Duration.TotalSeconds.ToString([Globalization.CultureInfo]::InvariantCulture) + '|' + $res.Text)
  }
}
$r.Dispose()
Write-Output ('ATLAS_TEXT:' + ($parts -join ' '))
"""


def check_wav(path: Path) -> float:
    """The length in seconds of a WAV Atlas can read (PCM), or an error that says what is wrong."""
    try:
        with wave.open(str(path), "rb") as w:
            if w.getcomptype() != "NONE":
                raise ToolError("That recording is compressed; give a plain (PCM) WAV file.")
            return w.getnframes() / max(1, w.getframerate())
    except (wave.Error, EOFError) as exc:
        raise ToolError("That is not a WAV recording Atlas can read.") from exc


def _run(path: Path, lang: str, cues: bool, timeout: float) -> str:
    if sys.platform != "win32":
        raise ToolError("Offline speech-to-text uses the recogniser built into Windows, so it works on Windows only.")
    seconds = check_wav(path)
    if seconds > 3600:
        raise ToolError("That recording is longer than an hour; split it first.")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS],
                       capture_output=True, text=True, timeout=timeout,
                       env={**os.environ, "ATLAS_STT_IN": str(path), "ATLAS_STT_LANG": lang,
                            **({"ATLAS_STT_CUES": "1"} if cues else {})},
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = r.stdout or ""
    if "ATLAS_NO_RECOGNIZER" in out:
        raise ToolError("Windows has no speech recogniser installed. Add one in Settings, Time & language, Speech "
                        "(English), then try again.")
    if r.returncode != 0 or "ATLAS_TEXT:" not in out:
        raise ToolError("The Windows recogniser could not read the recording: " + (r.stderr or out).strip()[-300:])
    return out


def cues_from(out: str) -> list[tuple[float, float, str]]:
    """(start, end, text) for each phrase the recogniser heard."""
    cues = []
    for line in out.splitlines():
        if line.startswith("ATLAS_CUE:"):
            try:
                start, dur, text = line[len("ATLAS_CUE:"):].split("|", 2)
                a = float(start.replace(",", "."))
                cues.append((a, a + max(0.5, float(dur.replace(",", "."))), text.strip()))
            except ValueError:
                continue
    cues = sorted((c for c in cues if c[2]), key=lambda c: c[0])
    fixed = []
    for start, end, text in cues:  # never overlapping: a cue ends before the next begins
        if fixed and start < fixed[-1][1]:
            fixed[-1] = (fixed[-1][0], max(fixed[-1][0] + 0.3, start), fixed[-1][2])
        fixed.append((start, end, text))
    return fixed


def srt(cues: list[tuple[float, float, str]], width: int = 42) -> str:
    """SubRip captions: numbered cues with times, at most two lines of about `width` characters each."""
    def stamp(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    out, n = [], 0
    for start, end, text in cues:
        words, lines, line = text.split(), [], ""
        for w in words:  # wrap; a long phrase becomes several cues of two lines
            if len(line) + len(w) + 1 > width and line:
                lines.append(line)
                line = w
            else:
                line = f"{line} {w}".strip()
        lines.append(line)
        chunks = [lines[i:i + 2] for i in range(0, len(lines), 2)]
        span = (end - start) / len(chunks)
        for k, chunk in enumerate(chunks):
            n += 1
            out.append(f"{n}\n{stamp(start + k * span)} --> {stamp(start + (k + 1) * span)}\n" + "\n".join(chunk) + "\n")
    return "\n".join(out)


def speech_spans(path: Path, frame: float = 0.02, min_gap: float = 0.25) -> list[tuple[float, float]]:
    """Where someone is speaking in a WAV: (start, end) of each loud stretch, split where a silence lasts at least
    `min_gap` seconds. Worked out from the sound itself, because the recogniser's own positions are unreliable."""
    import array
    import math

    levels = []
    with wave.open(str(path), "rb") as w:
        width, ch, rate = w.getsampwidth(), w.getnchannels(), w.getframerate()
        per = max(1, int(rate * frame))
        while True:
            raw = w.readframes(per)  # read a little at a time: an hour of audio never sits in memory at once
            if not raw:
                break
            if width == 1:
                xs = [b - 128 for b in raw[::4 * ch]]
            elif width in (2, 4):
                a = array.array("h" if width == 2 else "i")
                a.frombytes(raw[: len(raw) - len(raw) % width])
                if sys.byteorder == "big":
                    a.byteswap()
                xs = a[:: 4 * ch]  # every fourth sample of the first channel is plenty to hear loudness
            else:  # 24-bit: the top two bytes of a sample are enough
                xs = [int.from_bytes(raw[i + 1:i + 3], "little", signed=True) for i in range(0, len(raw) - 2, 12 * ch)]
            levels.append(math.sqrt(sum(x * x for x in xs) / max(1, len(xs))))
    if not levels or max(levels) == 0:
        return []
    loud = max(levels) * 0.08
    spans: list[list[float]] = []
    for k, lv in enumerate(levels):
        if lv < loud:
            continue
        t = k * frame
        if spans and t - spans[-1][1] < min_gap:
            spans[-1][1] = t + frame
        else:
            spans.append([t, t + frame])
    return [(round(a, 3), round(b, 3)) for a, b in spans if b - a >= 0.1]


def place(cues: list[tuple[float, float, str]], spans: list[tuple[float, float]]) -> list[tuple[float, float, str]]:
    """Put the recognised phrases, in order, on the stretches of speech: one each when the counts match (the
    closest stretches joined when there are more), else spread by word count over the speech."""
    if not cues or not spans:
        return cues
    spans = list(spans)
    while len(spans) > len(cues):  # join the two stretches with the shortest silence between them
        k = min(range(len(spans) - 1), key=lambda i: spans[i + 1][0] - spans[i][1])
        spans[k:k + 2] = [(spans[k][0], spans[k + 1][1])]
    if len(spans) == len(cues):
        return [(a, b, c[2]) for (a, b), c in zip(spans, cues)]
    total = sum(b - a for a, b in spans)
    words = [max(1, len(c[2].split())) for c in cues]
    out, done = [], 0

    def at(x: float) -> float:  # a point that far (in seconds of speech) into the speech
        for a, b in spans:
            if x <= b - a:
                return a + x
            x -= b - a
        return spans[-1][1]

    for c, n in zip(cues, words):
        start, done = done, done + n
        out.append((round(at(total * start / sum(words)), 3), round(at(total * done / sum(words)), 3), c[2]))
    return out


def captions(path: Path, lang: str = "en-US", timeout: float = 900) -> list[tuple[float, float, str]]:
    cues = cues_from(_run(path, lang, True, timeout))
    try:
        return place(cues, speech_spans(path))
    except (wave.Error, EOFError, ValueError):
        return cues


def transcribe(path: Path, lang: str = "en-US", timeout: float = 600) -> str:
    out = _run(path, lang, False, timeout)
    return out.split("ATLAS_TEXT:", 1)[1].strip()


def build_stt_tools() -> dict[str, Tool]:
    async def run(a):
        import asyncio

        from . import builtin

        src = str(a.get("source") or "").strip()
        p = builtin.inside(src)
        if not p.is_file():
            raise builtin.missing(src)
        note = ""
        if a.get("clean"):  # a noisy room: filter rumble, hiss and hum first (A60)
            from .desk import clean_audio

            p = await asyncio.to_thread(clean_audio, p)
            note = f", cleaned first into {p.name}"
        text = await asyncio.to_thread(transcribe, p, str(a.get("language") or "en-US"))
        return ToolResult(True, f"Transcribed offline ({check_wav(p):.0f} s of audio{note}):\n{text or '(no words recognised)'}")

    async def caption(a):
        import asyncio

        from . import builtin

        src = str(a.get("source") or "").strip()
        p = builtin.inside(src)
        if not p.is_file():
            raise builtin.missing(src)
        cues = await asyncio.to_thread(captions, p, str(a.get("language") or "en-US"))
        if not cues:
            raise ToolError("No words were recognised in that recording, so there are no captions to make.")
        out = p.with_suffix(".srt")
        builtin.before_write(out)
        out.write_text(srt(cues), encoding="utf-8")
        return ToolResult(True, f"Saved {out.relative_to(builtin.workspace()).as_posix()} ({len(cues)} phrases, made "
                          "offline). Video editors and YouTube take .srt captions; check the words before publishing.")

    return {
        "captions_make": Tool("captions_make", "Make captions (an .srt file with timings) from a WAV recording in "
                              "Atlas's folder, offline with the Windows recogniser.",
                              _obj({"source": {"type": "string"}, "language": {"type": "string"}}, ["source"]),
                              lambda a: Risk.WRITE, caption),
        "transcribe_offline": Tool("transcribe_offline", "Turn a WAV recording in Atlas's folder into text with the "
                                   "speech recogniser built into Windows, offline (nothing is sent anywhere). Set clean "
                                   "for a noisy recording (it is cleaned with ffmpeg first).",
                                   _obj({"source": {"type": "string"}, "language": {"type": "string"},
                                         "clean": {"type": "boolean"}}, ["source"]),
                                   lambda a: Risk.READ, run),
    }
