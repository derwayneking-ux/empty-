"""Translation and dubbing: a document translated by your AI brain into another language, saved as text, and (if
you want) read aloud by a Windows voice for that language.

The translation keeps paragraphs, names, numbers and Markdown. The audio is made offline with the voices installed
in Windows; Windows only has voices for the languages you have added (Settings, Time & language, Speech), and
Atlas says so instead of reading Spanish with an English voice.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Awaitable, Callable

from .config import LANGUAGES
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj, yes

TRANSLATE = ("You translate for a personal assistant. Translate the user's text into {lang}. Keep the meaning and "
             "tone, every paragraph break, names, numbers and Markdown exactly. Reply with the translation only: no "
             "notes, no quotes around it, nothing in the original language.")
CHUNK = 2500
_PS_VOICES = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name + '|' + $_.VoiceInfo.Culture.Name }
"""


NATIVE = {  # what a language calls itself, and other names people (and small brains) use
    "español": "Spanish", "espanol": "Spanish", "castellano": "Spanish", "français": "French", "francais": "French",
    "português": "Portuguese", "portugues": "Portuguese", "deutsch": "German", "italiano": "Italian",
    "nederlands": "Dutch", "kreyòl": "Haitian Creole", "kreyol": "Haitian Creole", "creole": "Haitian Creole",
    "haitian": "Haitian Creole", "papiamentu": "Papiamento", "हिन्दी": "Hindi", "中文": "Chinese",
    "mandarin": "Chinese", "العربية": "Arabic", "日本語": "Japanese", "한국어": "Korean", "русский": "Russian",
}


def language(name: str) -> tuple[str, str]:
    """('Spanish', 'es-ES') from a name, a native name ('español') or a code such as 'es' or 'pt-BR'."""
    n = name.strip()
    n = NATIVE.get(n.lower(), n)
    for k, code in LANGUAGES.items():
        if n.lower() in (k.lower(), code.lower(), code.split("-")[0].lower()):
            return k, code
    if re.fullmatch(r"[^\W\d_][^\W\d_ ()'-]*(?:[ ()'-]+[^\W\d_]+)*\)?", n) and len(n) <= 40:
        return n.title(), ""  # a language Atlas has no voice code for: translate, but no audio
    raise ToolError("Which language? For example Spanish, French, Portuguese or Haitian Creole.")


def chunks(text: str, size: int = CHUNK) -> list[str]:
    """The text in pieces of whole paragraphs, so a long document fits the brain."""
    out, cur = [], ""
    for para in re.split(r"(\n\s*\n)", text):
        if len(cur) + len(para) > size and cur.strip():
            out.append(cur)
            cur = ""
        cur += para
    if cur.strip():
        out.append(cur)
    return out


async def translate(text: str, lang: str, ask_ai: Callable[[str, str], Awaitable[str]]) -> str:
    parts = []
    for piece in chunks(text):
        lead = piece[: len(piece) - len(piece.lstrip())]
        tail = piece[len(piece.rstrip()):]
        out = (await ask_ai(TRANSLATE.format(lang=lang), piece.strip())).strip()
        out = re.sub(r"^(?:here is|here's) the translation[^:\n]*:\s*", "", out, flags=re.I)
        parts.append(lead + out + tail)
    return "".join(parts)


def voice_for(code: str, voices: list[tuple[str, str]]) -> str | None:
    """The installed voice for a language: the same region first (es-ES), then any (es-MX)."""
    if not code:
        return None
    exact = [n for n, c in voices if c.lower() == code.lower()]
    near = [n for n, c in voices if c.split("-")[0].lower() == code.split("-")[0].lower()]
    return (exact or near or [None])[0]


def windows_voices_by_language() -> list[tuple[str, str]]:
    from .audiobook import _powershell

    out = []
    for line in _powershell(_PS_VOICES, {}, 60).splitlines():
        if "|" in line:
            n, c = line.strip().rsplit("|", 1)
            out.append((n, c))
    return out


def build_dubbing_tools(ask_ai: Callable[[str, str], Awaitable[str]],
                        voices: Callable[[], list[tuple[str, str]]] = windows_voices_by_language,
                        speak: Callable[[str, Path, str, int], None] | None = None) -> dict[str, Tool]:
    async def run(a):
        import asyncio

        from . import builtin
        from .audiobook import expressive, synthesize
        from .productivity import read_document

        name, code = language(str(a.get("language") or ""))
        src = str(a.get("source") or "").strip()
        if src and not a.get("text") and not builtin.inside(src).is_file() and len(src.split()) >= 3:
            a = {**a, "text": src}  # the brain put the words to translate where a file name goes
            src = ""
        if src:
            p = builtin.inside(src)
            if not p.is_file():
                raise builtin.missing(src)
            text, stem, ext = read_document(src, 400_000), p.stem, (".md" if p.suffix.lower() == ".md" else ".txt")
        else:
            text, stem, ext = str(a.get("text") or ""), str(a.get("title") or "Translation"), ".txt"
        if len(text.split()) < 2:
            raise ToolError("Give the text, or the name of a document in Atlas's folder, to translate.")
        done = await translate(text, name, ask_ai)
        safe = re.sub(r"[^\w -]", "", stem)[:60].strip() or "Translation"
        out = builtin.inside(f"Studio/Translations/{safe} ({name}){ext}")
        out.parent.mkdir(parents=True, exist_ok=True)
        builtin.before_write(out)
        out.write_text(done, encoding="utf-8")
        msg = f"Saved the {name} translation as {out.relative_to(builtin.workspace()).as_posix()}."
        if yes(a.get("audio")):
            try:
                v = voice_for(code, await asyncio.to_thread(voices))
            except ToolError as exc:
                return ToolResult(True, msg + f" No audio: {exc}")
            if not v:
                return ToolResult(True, msg + f" No audio: Windows has no {name} voice on this computer. Add one in "
                                  "Settings, Time & language, Speech (Add voices), then ask again.")
            wav = out.with_suffix(".wav")
            builtin.before_write(wav)
            await asyncio.to_thread(speak or synthesize, expressive(done), wav, v, 0)
            msg += f" Read aloud by {v} as {wav.relative_to(builtin.workspace()).as_posix()}."
        return ToolResult(True, msg + " Machine translation: have a fluent speaker check it before you publish it.")

    s = {"type": "string"}
    return {
        "translate_doc": Tool("translate_doc", "Translate a document in Atlas's folder (or text) into another "
                              "language and save it; audio: true also reads it aloud with a Windows voice for that "
                              "language (dubbing), offline.",
                              _obj({"language": s, "source": s, "text": s, "title": s, "audio": {"type": "boolean"}},
                                   ["language"]), lambda a: Risk.WRITE, run),
    }
