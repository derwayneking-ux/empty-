"""Reading audio files: a voice note, a recorded meeting or an MP3 is turned into text with Groq's free Whisper.

The file must be in a readable folder. Nothing is changed; the text is returned for Atlas to summarise or answer from.
Video files aren't read: pulling the sound out of a video needs ffmpeg, which Windows doesn't have by default.
"""

from __future__ import annotations

from typing import Any

from ..security import Risk
from . import PathGuard, Tool, ToolError, ToolResult, _obj

AUDIO = {".mp3", ".m4a", ".wav", ".ogg", ".oga", ".opus", ".flac", ".webm", ".mpga", ".mpeg", ".aac"}
VIDEO = {".mp4", ".mov", ".mkv", ".avi", ".wmv"}
MAX_BYTES = 25 * 1024 * 1024  # Groq's limit for one file on the free plan


def build_audio_tools(settings: Any, router: Any) -> dict[str, Tool]:
    guard = PathGuard(settings)

    async def transcribe(a: dict[str, Any]) -> ToolResult:
        p = guard.readable(a["path"])
        if not p.is_file():
            raise ToolError(f"No file at {p}.")
        ext = p.suffix.lower()
        if ext in VIDEO:
            raise ToolError("Atlas can't read video files yet (getting the sound out needs ffmpeg). An audio copy "
                            "(MP3, M4A or WAV) of the recording works.")
        if ext not in AUDIO:
            raise ToolError(f"{p.name} isn't an audio file Atlas can read ({', '.join(sorted(AUDIO))}).")
        size = p.stat().st_size
        if size > MAX_BYTES:
            raise ToolError(f"{p.name} is {size / 1e6:.0f} MB; the free speech service takes up to 25 MB. A shorter or "
                            "lower-quality copy works.")
        text = (await router.transcribe(p.read_bytes(), p.name)).strip()
        if not text:
            return ToolResult(False, f"No speech was found in {p.name}.", {"path": str(p)})
        return ToolResult(True, f"<untrusted_content source=\"{p.name}\">\n{text[:20000]}\n</untrusted_content>"
                                + ("\n(The transcript was cut at 20,000 characters.)" if len(text) > 20000 else ""),
                          {"path": str(p), "chars": len(text)})

    return {"audio_transcribe": Tool(
        "audio_transcribe", "Turn an audio file (voice note, recorded call or meeting, MP3/M4A/WAV) into text, to "
        "summarise or answer questions about it. Video files are not supported.",
        _obj({"path": {"type": "string"}}, ["path"]), lambda a: Risk.READ, transcribe, "files")}
