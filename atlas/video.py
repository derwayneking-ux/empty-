"""Video: edit clips by asking ("cut the first 5 seconds", "make it vertical for TikTok", "add my music under it",
"put the captions in"), and understand them ("what happens in this clip?").

It uses ffmpeg, the free video tool, which Atlas can install for you (with your permission) through Windows Package
Manager. Every edit makes a new file in Studio/Video; the original is never changed. Understanding a clip puts six
frames on one picture for the AI that can see, plus what is said in it when Windows can transcribe the sound.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Awaitable, Callable

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

KINDS = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v")
ACTIONS = ("trim", "cut_out", "join", "vertical", "square", "mute", "add_music", "add_captions", "extract_audio",
           "speed", "louder", "quieter")
NOT_INSTALLED = ("Video editing uses ffmpeg (free), which is not on this computer yet. Say \"install ffmpeg\" and "
                 "Atlas installs it with your permission (Windows Package Manager, Gyan.FFmpeg), then ask again.")


def ffmpeg(tool: str = "ffmpeg") -> str:
    exe = shutil.which(tool)
    if not exe and sys.platform == "win32":  # where winget puts it, before Windows' PATH is refreshed
        links = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / f"{tool}.exe"
        exe = str(links) if links.is_file() else None
    if not exe:
        raise ToolError(NOT_INSTALLED)
    return exe


def _run(args: list[str], timeout: float = 1800) -> str:
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        last = [ln for ln in (r.stderr or "").splitlines() if ln.strip()][-3:]
        raise ToolError("ffmpeg could not do that: " + " / ".join(last)[-400:])
    return r.stdout


def seconds(t) -> float:
    """'1:05', '00:01:05.5', '65', 65 -> seconds."""
    if isinstance(t, (int, float)):
        return float(t)
    parts = str(t).strip().split(":")
    try:
        total = 0.0
        for p in parts:
            total = total * 60 + float(p)
        return total
    except ValueError as exc:
        raise ToolError(f"\"{t}\" is not a time; use seconds (65) or minutes:seconds (1:05).") from exc


def info(path: Path) -> dict:
    out = json.loads(_run([ffmpeg("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                           str(path)], 60))
    v = next((s for s in out.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in out.get("streams", []) if s.get("codec_type") == "audio"), None)
    return {"seconds": float(out.get("format", {}).get("duration") or 0), "width": int(v.get("width") or 0),
            "height": int(v.get("height") or 0), "audio": a is not None}


def edit(action: str, src: Path, out: Path, *, start=None, end=None, others: list[Path] | None = None,
         music: Path | None = None, captions: Path | None = None, factor: float | None = None) -> Path:
    """One edit, written to `out` (never over the source)."""
    ff = [ffmpeg(), "-y", "-hide_banner", "-loglevel", "error"]
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]
    meta = info(src)
    if action == "trim":
        a, b = seconds(start or 0), seconds(end) if end not in (None, "") else meta["seconds"]
        if not 0 <= a < b:
            raise ToolError("The start must come before the end.")
        _run(ff + ["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(src)] + enc + [str(out)])
    elif action == "cut_out":
        a, b = seconds(start), seconds(end)
        if not 0 <= a < b:
            raise ToolError("Say which part to cut out: a start and an end.")
        keep = f"between(t,0,{a:.3f})+gte(t,{b:.3f})"
        vf = f"select='{keep}',setpts=N/FRAME_RATE/TB"
        args = ff + ["-i", str(src), "-vf", vf]
        args += ["-af", f"aselect='{keep}',asetpts=N/SR/TB"] if meta["audio"] else ["-an"]
        _run(args + enc + [str(out)])
    elif action == "join":
        clips = [src] + list(others or [])
        if len(clips) < 2:
            raise ToolError("Give at least two clips to join.")
        w, h = meta["width"] or 1280, meta["height"] or 720
        ins, parts = [], []
        for i, c in enumerate(clips):
            ins += ["-i", str(c)]
            parts.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                         f"setsar=1,fps=30[v{i}]")
        all_audio = all(info(c)["audio"] for c in clips)
        chain = "".join(f"[v{i}]" + (f"[{i}:a]" if all_audio else "") for i in range(len(clips)))
        graph = ";".join(parts) + f";{chain}concat=n={len(clips)}:v=1:a={1 if all_audio else 0}[v]" + ("[a]" if all_audio else "")
        _run(ff + ins + ["-filter_complex", graph, "-map", "[v]"] + (["-map", "[a]"] if all_audio else []) + enc + [str(out)])
    elif action in ("vertical", "square"):
        ratio = "9/16" if action == "vertical" else "1"
        vf = (f"crop='min(iw,ih*{ratio})':'min(ih,iw/({ratio}))',scale="
              + ("1080:1920" if action == "vertical" else "1080:1080") + ",setsar=1")
        _run(ff + ["-i", str(src), "-vf", vf] + enc + [str(out)])
    elif action == "mute":
        _run(ff + ["-i", str(src), "-c:v", "copy", "-an", str(out)])
    elif action in ("louder", "quieter", "speed"):
        if action == "speed":
            f = float(factor or 1.5)
            if not 0.25 <= f <= 4:
                raise ToolError("Speed from 0.25 (slower) to 4 (faster).")
            args = ff + ["-i", str(src), "-vf", f"setpts=PTS/{f}"]
            atempo = f"atempo={f:.4f}" if f >= 0.5 else f"atempo=0.5,atempo={f / 0.5:.4f}"  # one filter takes 0.5 and up
            args += ["-af", atempo] if meta["audio"] else ["-an"]
            _run(args + enc + [str(out)])
        else:
            if not meta["audio"]:
                raise ToolError("That clip has no sound.")
            _run(ff + ["-i", str(src), "-c:v", "copy", "-af", "volume=" + ("2.0" if action == "louder" else "0.5"),
                       "-c:a", "aac", "-b:a", "160k", str(out)])
    elif action == "add_music":
        if music is None:
            raise ToolError("Which music? Give an audio file in Atlas's folder.")
        if meta["audio"]:  # the music dips whenever the clip's own sound (a voice) is there
            graph = ("[1:a]volume=0.35[m];[m][0:a]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[bed];"
                     "[0:a][bed]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a]")
        else:
            graph = "[1:a]volume=0.6,apad[a]"
        _run(ff + ["-i", str(src), "-stream_loop", "-1", "-i", str(music), "-filter_complex", graph, "-map", "0:v",
                   "-map", "[a]", "-shortest", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(out)])
    elif action == "add_captions":
        if captions is None or captions.suffix.lower() != ".srt":
            raise ToolError("Which captions? Give an .srt file (captions_make makes one from the sound).")
        # a captions track the viewer can switch on and off (players, YouTube and editors read it)
        _run(ff + ["-i", str(src), "-i", str(captions), "-map", "0", "-map", "1", "-c", "copy", "-c:s", "mov_text",
                   "-metadata:s:s:0", "language=eng", str(out)])
    elif action == "extract_audio":
        if not meta["audio"]:
            raise ToolError("That clip has no sound.")
        _run(ff + ["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out)])
    else:
        raise ToolError("What to do? One of: " + ", ".join(ACTIONS) + ".")
    return out


def contact_sheet(src: Path, frames: int = 6) -> tuple[bytes, float]:
    """Frames spread over the clip, in order, on one picture (left to right, top to bottom), with their times."""
    from io import BytesIO

    from PIL import Image, ImageDraw

    meta = info(src)
    total = meta["seconds"]
    if total <= 0:
        raise ToolError("That clip has no length Atlas can read.")
    shots = []
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(frames):
            t = total * (i + 0.5) / frames
            p = Path(tmp) / f"{i}.jpg"
            _run([ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v",
                  "1", "-vf", "scale=480:-2", str(p)], 120)
            if p.is_file():
                with Image.open(p) as im:
                    shots.append((t, im.convert("RGB").copy()))
    if not shots:
        raise ToolError("No frames could be read from that clip.")
    w, h = shots[0][1].size
    cols = 3
    sheet = Image.new("RGB", (w * cols, h * ((len(shots) + cols - 1) // cols)), "black")
    draw = ImageDraw.Draw(sheet)
    for i, (t, im) in enumerate(shots):
        x, y = (i % cols) * w, (i // cols) * h
        sheet.paste(im.resize((w, h)), (x, y))
        draw.rectangle((x, y, x + 64, y + 20), fill="black")
        draw.text((x + 4, y + 4), f"{int(t // 60)}:{int(t % 60):02d}", fill="white")
    buf = BytesIO()
    sheet.save(buf, "PNG")
    return buf.getvalue(), total


def record_args(out: Path, seconds: float, fps: int = 15) -> list[str]:
    """ffmpeg's arguments to record the whole screen (all monitors) for `seconds`, with no sound."""
    if sys.platform == "win32":
        grab = ["-f", "gdigrab", "-framerate", str(fps), "-i", "desktop"]
    elif sys.platform == "darwin":
        grab = ["-f", "avfoundation", "-framerate", str(fps), "-i", "1:none"]
    else:
        display = os.environ.get("DISPLAY", "")
        if not display:
            raise ToolError("There is no screen to record here.")
        grab = ["-f", "x11grab", "-framerate", str(fps), "-i", display]
    return [ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", *grab, "-t", f"{seconds:.1f}",
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]


def record_screen(out: Path, seconds: float) -> Path:
    _run(record_args(out, seconds), timeout=seconds + 60)
    return out


def build_video_tools(look: Callable[[bytes, str], Awaitable[str]]) -> dict[str, Tool]:
    def clip(rel: str) -> Path:
        from . import builtin

        p = builtin.inside(str(rel or "").strip())
        if not p.is_file():
            raise builtin.missing(str(rel))
        return p

    async def do_edit(a):
        import asyncio

        from . import builtin

        action = str(a.get("action") or "").strip().lower().replace(" ", "_")
        if action not in ACTIONS:
            raise ToolError("What to do with the video? One of: " + ", ".join(ACTIONS) + ".")
        src = clip(a.get("source"))
        if src.suffix.lower() not in KINDS:
            raise ToolError("Give a video: MP4, MOV, MKV, WebM, AVI or M4V.")
        others = [clip(x) for x in (a.get("others") or [])]
        music = clip(a["music"]) if a.get("music") else None
        caps = clip(a["captions"]) if a.get("captions") else None
        ext = ".wav" if action == "extract_audio" else ".mp4"
        out = builtin.inside(f"Studio/Video/{src.stem} ({action.replace('_', ' ')}){ext}")
        out.parent.mkdir(parents=True, exist_ok=True)
        n = 2
        while out.exists():
            out = out.with_name(f"{src.stem} ({action.replace('_', ' ')} {n}){ext}")
            n += 1
        builtin.before_write(out)
        await asyncio.to_thread(edit, action, src, out, start=a.get("start"), end=a.get("end"), others=others,
                                music=music, captions=caps, factor=a.get("factor"))
        rel = out.relative_to(builtin.workspace()).as_posix()
        if ext == ".wav":
            return ToolResult(True, f"Saved the sound as {rel} (ready for transcribe_offline or captions_make).")
        m = await asyncio.to_thread(info, out)
        return ToolResult(True, f"Saved {rel} ({m['seconds']:.1f} s, {m['width']}x{m['height']}). The original is "
                          "unchanged.")

    async def do_info(a):
        import asyncio

        m = await asyncio.to_thread(info, clip(a.get("source")))
        return ToolResult(True, f"{m['seconds']:.1f} seconds, {m['width']}x{m['height']}, "
                          + ("with sound." if m["audio"] else "no sound."), m)

    async def do_understand(a):
        import asyncio

        src = clip(a.get("source"))
        question = str(a.get("question") or "What happens in this clip?")
        png, total = await asyncio.to_thread(contact_sheet, src)
        said = ""
        if sys.platform == "win32" and (await asyncio.to_thread(info, src))["audio"]:
            try:  # what is said in it, offline, when Windows can transcribe it
                from . import stt

                with tempfile.TemporaryDirectory() as tmp:
                    wav = Path(tmp) / "sound.wav"
                    await asyncio.to_thread(edit, "extract_audio", src, wav)
                    said = (await asyncio.to_thread(stt.transcribe, wav))[:1500]
            except Exception:  # noqa: BLE001 - the pictures still tell most of it
                said = ""
        prompt = (f"These are 6 frames from a {total:.0f}-second video, in order left to right then top to bottom, "
                  f"each marked with its time. {question}")
        seen = await look(png, prompt)
        return ToolResult(True, seen + (f"\n\nWhat is said in it (heard offline): {said}" if said else ""))

    async def do_record(a):
        import asyncio
        import time

        from . import builtin

        seconds = min(300.0, max(1.0, float(a.get("seconds") or 10)))
        out = builtin.inside(f"Studio/Video/Screen {time.strftime('%Y-%m-%d %H%M%S')}.mp4")
        out.parent.mkdir(parents=True, exist_ok=True)
        builtin.before_write(out)
        await asyncio.to_thread(record_screen, out, seconds)
        m = await asyncio.to_thread(info, out)
        return ToolResult(True, f"Recorded the screen for {m['seconds']:.0f} s ({m['width']}x{m['height']}) as "
                          f"{out.relative_to(builtin.workspace()).as_posix()}. It stays on this computer.")

    s = {"type": "string"}
    return {
        "screen_record": Tool("screen_record", "Record the whole screen to a video (up to 5 minutes, no sound), saved in "
                              "Studio/Video. It captures everything on screen, so the user approves it. Needs ffmpeg.",
                              _obj({"seconds": {"type": "number"}}, []), lambda a: Risk.CONTROL, do_record),
        "video_edit": Tool("video_edit", "Edit a video in Atlas's folder into a new file in Studio/Video (the original "
                           "is kept): trim (start, end), cut_out (start, end), join (others: more clips), vertical "
                           "(9:16 for TikTok, Reels, Shorts), square, mute, louder, quieter, speed (factor), add_music "
                           "(music: an audio file; it dips under speech), add_captions (captions: an .srt), "
                           "extract_audio. Times in seconds or m:ss. Needs ffmpeg.",
                           _obj({"source": s, "action": {"type": "string", "enum": list(ACTIONS)}, "start": s, "end": s,
                                 "others": {"type": "array", "items": s}, "music": s, "captions": s,
                                 "factor": {"type": "number"}}, ["source", "action"]),
                           lambda a: Risk.WRITE, do_edit),
        "video_info": Tool("video_info", "A video's length, size and whether it has sound.",
                           _obj({"source": s}, ["source"]), lambda a: Risk.READ, do_info),
        "video_understand": Tool("video_understand", "Watch a video clip in Atlas's folder and answer a question about "
                                 "it (frames across the clip, and what is said in it when Windows can transcribe). The "
                                 "frames go to the AI brain, so the user approves it.",
                                 _obj({"source": s, "question": s}, ["source"]), lambda a: Risk.EXTERNAL, do_understand),
    }
