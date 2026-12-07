"""Music under narration: lowered under the voice, up in the pauses, faded in and out, in the narration's format."""

import array
import math
import struct
import wave

import pytest

from atlas import mixing


def _wav(path, parts, rate=16000, ch=1, freq=220, amp=8000):
    frames = []
    for secs, loud in parts:
        for i in range(int(secs * rate)):
            x = int(amp * math.sin(2 * math.pi * freq * i / rate)) if loud else 0
            frames.extend([x] * ch)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(frames)}h", *frames))


def _rms(samples):
    return math.sqrt(sum(x * x for x in samples) / max(1, len(samples)))


def test_the_music_drops_under_speech_and_rises_in_pauses():
    g = mixing.gains([(1.0, 2.0)], total=6.0, level=0.2, duck=0.05, lead=1.0, fade_in=0, fade_out=0)
    at = lambda t: g[int(t / mixing.FRAME)]  # noqa: E731
    assert at(0.5) == pytest.approx(0.2, abs=0.01)     # before the voice: full bed
    assert at(2.5) == pytest.approx(0.05, abs=0.01)    # under the voice
    assert at(5.5) == pytest.approx(0.2, abs=0.02)     # after it: back up
    faded = mixing.gains([], total=6.0, level=0.2, duck=0.05, lead=0)
    assert faded[0] == 0 and faded[-1] < 0.01          # faded in and out


def test_a_mix_in_the_narrations_format_with_music_first_and_last(tmp_path):
    voice, music, out = tmp_path / "voice.wav", tmp_path / "music.wav", tmp_path / "out.wav"
    _wav(voice, [(0.5, False), (2.0, True), (2.0, False), (1.5, True), (0.5, False)], rate=16000, ch=1)
    _wav(music, [(1.3, True)], rate=44100, ch=2, freq=440, amp=12000)  # shorter than the voice: it repeats
    info = mixing.mix_under(voice, music, out, level=0.25, duck=0.05, lead=1.5, tail=2.5)
    assert info["speech"] == 2
    with wave.open(str(out), "rb") as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 16000, 2)
        assert abs(w.getnframes() / 16000 - (1.5 + 6.5 + 2.5)) < 0.05
        s = array.array("h", w.readframes(w.getnframes()))
    sec = lambda a, b: s[int(a * 16000):int(b * 16000)]  # noqa: E731
    lead = _rms(sec(1.0, 1.4))                # music alone, before the voice
    pause = _rms(sec(1.5 + 3.4, 1.5 + 3.9))    # in a long pause between sentences: music only, back up
    under = _rms(sec(1.5 + 2.55, 1.5 + 2.75))  # just after the voice: the bed is still low
    assert lead > 1000 and pause > 1000 and under < pause / 2
    assert _rms(sec(0, 0.02)) < lead / 5 and _rms(s[-320:]) < lead / 5   # faded in and out
    # under the voice the bed is lowered: the voice dominates
    loud_voice = _rms(sec(1.5 + 1.0, 1.5 + 1.5))
    assert loud_voice > 4000


def test_formats_are_converted_and_bad_files_explained(tmp_path):
    st = array.array("h", [100, 300, -100, -300])
    assert list(mixing.convert(st, 8000, 2, 8000, 1)) == [200, -200]
    assert list(mixing.convert(array.array("h", [1, 2]), 8000, 1, 16000, 2)) == [1, 1, 1, 1, 2, 2, 2, 2]
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not a wav")
    with pytest.raises(mixing.ToolError, match="not a WAV"):
        mixing.read_pcm16(bad)
