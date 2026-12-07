"""A real check on Windows: the built-in voices make audio files (an audiobook chapter and a two-voice script).
    python tests/windows_audio_check.py
Exits non-zero, with the reason, if any step fails."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
import tempfile
import time

os.environ.setdefault("ATLAS_DATA_DIR", tempfile.mkdtemp())
os.environ.setdefault("ATLAS_WORKSPACE", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from atlas import audiobook, builtin  # noqa: E402


def step(name, fn):
    t = time.monotonic()
    try:
        r = fn()
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL {name}: {type(exc).__name__}: {exc}")
        sys.exit(1)
    print(f"ok   {name} ({time.monotonic() - t:.1f} s){': ' + str(r)[:200] if r is not None else ''}")
    return r


voices = step("the Windows voices are there", audiobook.windows_voices)
if not voices:
    print("FAIL no Windows voices installed")
    sys.exit(1)
tools = audiobook.build_audio_tools()
out = step("an audiobook, one file per chapter", lambda: asyncio.run(tools["audiobook_make"].run(
    {"text": "# The Market\nIt was early, and the vendors were setting up.\n# Rain\nThen the rain came down hard.",
     "title": "Check"})).output)
folder = builtin.workspace() / "Studio" / "Audiobooks" / "Check"
files = sorted(folder.glob("*.wav"))
step("two chapter files, each with real sound", lambda: [f"{f.name}: {audiobook.seconds(f):.1f} s" for f in files]
     if len(files) == 2 and all(audiobook.seconds(f) > 1.0 for f in files) else (_ for _ in ()).throw(AssertionError(files)))
out = step("a script read by a cast of voices", lambda: asyncio.run(tools["script_read"].run(
    {"text": "ANA: Good morning, Marcus.\nMARCUS: Morning, Ana. Is the stall ready?", "title": "Scene"})).output)
f = next((builtin.workspace() / "Studio" / "Audiobooks").glob("*Scene.wav"))
step("the script file has both lines", lambda: f"{audiobook.seconds(f):.1f} s" if audiobook.seconds(f) > 2.0
     else (_ for _ in ()).throw(AssertionError("too short")))
# expressive reading: the same words with pauses between paragraphs and at an ellipsis come out longer, in SSML
tmp = Path(tempfile.mkdtemp())
words = 'The market was quiet...\n\n"Is anyone there?" she asked.\n\nNobody answered!'


def longer():
    audiobook.synthesize(words, tmp / "plain.wav")
    audiobook.synthesize(audiobook.expressive(words), tmp / "ssml.wav")
    a, b = audiobook.seconds(tmp / "plain.wav"), audiobook.seconds(tmp / "ssml.wav")
    if not b > a + 0.8:
        raise AssertionError(f"expressive {b:.2f} s is not longer than plain {a:.2f} s")
    return f"plain {a:.2f} s, expressive {b:.2f} s"


step("expressive reading pauses where a person would", longer)
print("Windows audio: all checks passed")
