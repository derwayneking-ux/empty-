"""A real check of offline speech-to-text on Windows: a Windows voice reads a sentence into a WAV, then the Windows
recogniser turns it back into words, with no internet.
    python tests/windows_stt_check.py"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from atlas import audiobook, stt  # noqa: E402

assert sys.platform == "win32", "run this on Windows"
SAID = "Please remind me to buy bread and milk tomorrow morning"
wav = Path(tempfile.mkdtemp()) / "said.wav"
t = time.monotonic()
audiobook.synthesize(SAID, wav, rate=-2)
print(f"ok   a Windows voice said it ({stt.check_wav(wav):.1f} s of audio)")
try:
    heard = stt.transcribe(wav)
except Exception as exc:  # noqa: BLE001
    print(f"FAIL offline speech-to-text: {exc}")
    sys.exit(1)
want = set(SAID.lower().split())
got = set(heard.lower().replace(".", "").replace(",", "").split())
share = len(want & got) / len(want)
print(f"ok   heard offline in {time.monotonic() - t:.1f} s: {heard!r} ({share:.0%} of the words)")
if share < 0.6:
    print("FAIL too few words recognised")
    sys.exit(1)
# captions with timings, from a recording with two sentences
two = Path(tempfile.mkdtemp()) / "two.wav"
audiobook.synthesize("The market opens at six. The rain stops by noon.", two, rate=-2)
cues = stt.captions(two)
print(f"ok   captions: {cues}")
text = stt.srt(cues)
in_order = all(cues[i + 1][0] >= cues[i][1] - 0.05 and cues[i + 1][0] > cues[i][0] + 0.5 for i in range(len(cues) - 1))
if not cues or " --> " not in text or any(b < a for a, b, _ in cues) or cues[0][0] > 2.0 or not in_order:
    print("FAIL the captions are not right")
    sys.exit(1)
print(text)
print("Windows offline speech-to-text: check passed")
