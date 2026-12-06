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
while ($true) { $res = $r.Recognize(); if ($res -eq $null) { break }; $parts += $res.Text }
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


def transcribe(path: Path, lang: str = "en-US", timeout: float = 600) -> str:
    if sys.platform != "win32":
        raise ToolError("Offline speech-to-text uses the recogniser built into Windows, so it works on Windows only.")
    seconds = check_wav(path)
    if seconds > 3600:
        raise ToolError("That recording is longer than an hour; split it first.")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS],
                       capture_output=True, text=True, timeout=timeout,
                       env={**os.environ, "ATLAS_STT_IN": str(path), "ATLAS_STT_LANG": lang},
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = r.stdout or ""
    if "ATLAS_NO_RECOGNIZER" in out:
        raise ToolError("Windows has no speech recogniser installed. Add one in Settings, Time & language, Speech "
                        "(English), then try again.")
    if r.returncode != 0 or "ATLAS_TEXT:" not in out:
        raise ToolError("The Windows recogniser could not read the recording: " + (r.stderr or out).strip()[-300:])
    return out.split("ATLAS_TEXT:", 1)[1].strip()


def build_stt_tools() -> dict[str, Tool]:
    async def run(a):
        import asyncio

        from . import builtin

        src = str(a.get("source") or "").strip()
        p = builtin.inside(src)
        if not p.is_file():
            raise builtin.missing(src)
        text = await asyncio.to_thread(transcribe, p, str(a.get("language") or "en-US"))
        return ToolResult(True, f"Transcribed offline ({check_wav(p):.0f} s of audio):\n{text or '(no words recognised)'}")

    return {
        "transcribe_offline": Tool("transcribe_offline", "Turn a WAV recording in Atlas's folder into text with the "
                                   "speech recogniser built into Windows, offline (nothing is sent anywhere).",
                                   _obj({"source": {"type": "string"}, "language": {"type": "string"}}, ["source"]),
                                   lambda a: Risk.READ, run),
    }
