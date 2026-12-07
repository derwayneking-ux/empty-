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


def _wav(path, parts, rate=16000):
    """A WAV of (seconds, loud?) parts: a tone where loud, silence otherwise."""
    import math
    import struct
    import wave

    frames = []
    for secs, loud in parts:
        for i in range(int(secs * rate)):
            frames.append(int(8000 * math.sin(2 * math.pi * 220 * i / rate)) if loud else 0)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(frames)}h", *frames))


def test_captions_are_timed_from_the_sound_itself(tmp_path):
    from atlas import stt

    p = tmp_path / "two.wav"
    _wav(p, [(0.3, False), (1.8, True), (0.6, False), (1.5, True), (0.4, False)])
    spans = stt.speech_spans(p)
    assert len(spans) == 2
    assert abs(spans[0][0] - 0.3) < 0.05 and abs(spans[0][1] - 2.1) < 0.05
    assert abs(spans[1][0] - 2.7) < 0.05 and abs(spans[1][1] - 4.2) < 0.05
    # what Windows gave on the CI runner: the second phrase placed inside the first
    wrong = [(0.0, 2.0, "The market opens at six"), (0.19, 2.07, "the rain stops by noon")]
    cues = stt.place(wrong, spans)
    assert [c[2] for c in cues] == ["The market opens at six", "the rain stops by noon"]
    assert cues[0][1] <= cues[1][0] and cues[1][0] > 2.5


def test_placing_phrases_when_the_counts_differ():
    from atlas import stt

    three = [(0, 1, "one two"), (0, 1, "three four"), (0, 1, "five six")]
    # more stretches than phrases: the closest are joined
    assert [c[:2] for c in stt.place(three, [(0, 1), (1.1, 2), (3, 4), (5, 6)])] == [(0, 2), (3, 4), (5, 6)]
    # fewer: spread by words over the speech, in order, never overlapping
    out = stt.place(three, [(0.0, 3.0)])
    assert [round(c[0], 2) for c in out] == [0.0, 1.0, 2.0] and out[-1][1] == 3.0
    assert stt.place(three, []) == three
