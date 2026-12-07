"""Music under narration: a music bed mixed beneath a spoken recording (an audiobook chapter, a podcast, a voice-over),
lowered whenever someone is speaking and brought back up in the pauses ("ducking"), faded in and out.

Everything is done on the computer with WAV files: no internet, no extra programs. Use music you have the rights to.
"""

from __future__ import annotations

import array
import sys
import wave
from pathlib import Path

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

FRAME = 0.02  # seconds per loudness step


def read_pcm16(path: Path, max_seconds: float = 3600) -> tuple[array.array, int, int]:
    """All the samples of a WAV as 16-bit numbers (interleaved), with its sample rate and channel count."""
    try:
        with wave.open(str(path), "rb") as w:
            if w.getcomptype() != "NONE":
                raise ToolError(f"{path.name} is compressed; give a plain (PCM) WAV file.")
            width, ch, rate, n = w.getsampwidth(), w.getnchannels(), w.getframerate(), w.getnframes()
            if n / max(1, rate) > max_seconds:
                raise ToolError(f"{path.name} is longer than {max_seconds / 60:.0f} minutes.")
            raw = w.readframes(n)
    except (wave.Error, EOFError) as exc:
        raise ToolError(f"{path.name} is not a WAV recording Atlas can read.") from exc
    out = array.array("h")
    if width == 2:
        out.frombytes(raw[: len(raw) - len(raw) % 2])
        if sys.byteorder == "big":
            out.byteswap()
    elif width == 1:
        out.extend((b - 128) << 8 for b in raw)
    elif width == 3:
        out.extend(int.from_bytes(raw[i + 1:i + 3], "little", signed=True) for i in range(0, len(raw) - 2, 3))
    elif width == 4:
        a = array.array("i")
        a.frombytes(raw[: len(raw) - len(raw) % 4])
        if sys.byteorder == "big":
            a.byteswap()
        out.extend(x >> 16 for x in a)
    else:
        raise ToolError(f"{path.name} has a sample size Atlas cannot read.")
    return out, rate, ch


def convert(samples: array.array, rate: int, ch: int, to_rate: int, to_ch: int) -> array.array:
    """The same sound with another sample rate and channel count (for a background bed, simple and fast)."""
    if ch != to_ch:  # to mono by averaging the channels, from mono by copying it to each
        mono = samples if ch == 1 else array.array("h", (sum(samples[i:i + ch]) // ch
                                                          for i in range(0, len(samples) - ch + 1, ch)))
        samples = mono if to_ch == 1 else array.array("h", (x for x in mono for _ in range(to_ch)))
        ch = to_ch
    if rate != to_rate:
        frames = len(samples) // ch
        new = int(frames * to_rate / rate)
        step = rate / to_rate
        samples = array.array("h", (samples[int(i * step) * ch + c] for i in range(new) for c in range(ch)))
    return samples


def gains(spans: list[tuple[float, float]], total: float, level: float, duck: float, lead: float,
          fade_in: float = 1.0, fade_out: float = 2.0) -> list[float]:
    """The music's loudness for each step of the mixed recording: `level` in the pauses, `duck` under speech
    (starting a moment before it and lasting a moment after), eased between them, faded in and out."""
    n = int(total / FRAME) + 1
    target = [level] * n
    for a, b in spans:
        for k in range(max(0, int((lead + a - 0.25) / FRAME)), min(n, int((lead + b + 0.4) / FRAME) + 1)):
            target[k] = duck
    out, g = [], target[0]
    for k in range(n):  # ease towards the target, so the music never jumps
        g += (target[k] - g) * (0.35 if target[k] < g else 0.12)
        t = k * FRAME
        fade = min(1.0, t / fade_in if fade_in else 1.0, (total - t) / fade_out if fade_out else 1.0)
        out.append(max(0.0, g * fade))
    return out


def mix_under(narration: Path, music: Path, out: Path, level: float = 0.22, duck: float = 0.07,
              lead: float = 1.5, tail: float = 2.5) -> dict:
    """Write `out`: `lead` seconds of music, the narration over the music (lowered under speech), `tail` seconds of
    music to finish. The music repeats if it is shorter than the narration."""
    from .stt import speech_spans

    voice, rate, ch = read_pcm16(narration)
    bed, mrate, mch = read_pcm16(music, max_seconds=1800)
    bed = convert(bed, mrate, mch, rate, ch)
    if not voice or not bed:
        raise ToolError("One of the recordings has no sound in it.")
    spans = speech_spans(narration)
    frames = len(voice) // ch
    start, total_frames = int(lead * rate), int(lead * rate) + frames + int(tail * rate)
    g = gains(spans, total_frames / rate, level, duck, lead)
    per = max(1, int(FRAME * rate))
    mixed = array.array("h")
    blen = len(bed)
    zeros = array.array("h", [0]) * (per * ch)

    def music_at(i: int, n: int) -> array.array:  # n samples of the bed from sample i, repeating it as needed
        i %= blen
        seg = bed[i:i + n]
        while len(seg) < n:
            seg += bed[: n - len(seg)]
        return seg

    for k in range(0, total_frames, per):  # a constant music loudness within each step
        gain = g[min(len(g) - 1, k // per)]
        n = (min(total_frames, k + per) - k) * ch
        a, b = (k - start) * ch, (k - start) * ch + n
        if b <= 0 or a >= len(voice):
            v = zeros[:n]
        else:
            v = zeros[: max(0, -a)] + voice[max(0, a):b]
            v += zeros[: n - len(v)]
        mixed.extend([32767 if x > 32767 else -32768 if x < -32768 else x
                      for x in [int(s + m * gain) for s, m in zip(v, music_at(k * ch, n))]])
    if sys.byteorder == "big":
        mixed.byteswap()
    with wave.open(str(out), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(mixed.tobytes())
    return {"seconds": total_frames / rate, "speech": len(spans)}


def build_mixing_tools() -> dict[str, Tool]:
    async def run(a):
        import asyncio

        from . import builtin

        names = {}
        for key in ("narration", "music"):
            rel = str(a.get(key) or "").strip()
            p = builtin.inside(rel)
            if not p.is_file():
                raise builtin.missing(rel)
            if p.suffix.lower() != ".wav":
                raise ToolError(f"{p.name} is not a WAV file. Atlas mixes WAV recordings (an audiobook chapter Atlas "
                                "made is one; music can be saved as WAV from most audio players).")
            names[key] = p
        level = min(0.6, max(0.05, float(a.get("music_level") or 0.22)))
        out = names["narration"].with_name(names["narration"].stem + " with music.wav")
        builtin.before_write(out)
        info = await asyncio.to_thread(mix_under, names["narration"], names["music"], out, level, min(level, level / 3))
        return ToolResult(True, f"Saved {out.relative_to(builtin.workspace()).as_posix()} ({info['seconds']:.0f} s): the "
                          f"music starts first, drops under the voice ({info['speech']} stretches of speech), rises in "
                          "the pauses and fades out at the end. Only use music you have the rights to.")

    return {
        "music_under": Tool("music_under", "Mix a music bed under a narration or podcast (WAV files in Atlas's folder): "
                            "the music is lowered while someone speaks and faded in and out. Offline.",
                            _obj({"narration": {"type": "string"}, "music": {"type": "string"},
                                  "music_level": {"type": "number", "description": "0.05 to 0.6, default 0.22"}},
                                 ["narration", "music"]),
                            lambda a: Risk.WRITE, run),
    }
