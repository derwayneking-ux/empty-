"""Offline speech-to-text: the parts that do not need Windows (the real recogniser runs in windows_stt_check.py)."""

from __future__ import annotations

import sys
import wave

import pytest

from atlas import stt
from atlas.tools import ToolError


def test_only_plain_wav_recordings(tmp_path):
    good = tmp_path / "a.wav"
    with wave.open(str(good), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(b"\0\0" * 32000)
    assert stt.check_wav(good) == 2.0
    (tmp_path / "b.wav").write_bytes(b"not a recording")
    with pytest.raises(ToolError, match="not a WAV"):
        stt.check_wav(tmp_path / "b.wav")
    if sys.platform != "win32":
        with pytest.raises(ToolError, match="Windows only"):
            stt.transcribe(good)



def test_captions_from_the_recogniser_timings():
    out = ("ATLAS_CUE:0.42|2.1|Please remind me to buy bread\nATLAS_CUE:3,5|1.2|and milk tomorrow\n"
           "ATLAS_CUE:bad line\nATLAS_TEXT:Please remind me to buy bread and milk tomorrow\n")
    cues = stt.cues_from(out)
    assert cues == [(0.42, 2.52, "Please remind me to buy bread"), (3.5, 4.7, "and milk tomorrow")]
    text = stt.srt(cues)
    assert text.startswith("1\n00:00:00,420 --> 00:00:02,520\nPlease remind me to buy bread\n")
    assert "2\n00:00:03,500 --> 00:00:04,700\nand milk tomorrow" in text
    long = stt.srt([(0.0, 10.0, "word " * 40)])
    assert long.count(" --> ") == 3 and all(len(x) <= 42 for x in long.splitlines() if x and "-->" not in x and not x.isdigit())
