"""How Atlas words its replies: normal, terse or ultra terse.

The terse and ultra styles are adapted from the caveman and ultracave skills by Julius Brussee
(https://github.com/JuliusBrussee/caveman, Apache-2.0): the rules were rewritten for a personal assistant (no
terminal, hooks or slash commands) and the exceptions kept. The original skills ship unchanged in
data/skills/caveman. "Caveman" is a trademark of Julius Brussee; Atlas names these styles after what they do.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from .security import Risk
from .tools import Tool, ToolResult, _obj

STYLES: dict[str, dict[str, str]] = {
    "normal": {"label": "Normal", "about": "Atlas's usual warm, concise replies."},
    "terse": {"label": "Terse", "about": "Answer first, no filler, every fact kept. Adapted from the caveman skill."},
    "ultra": {"label": "Ultra terse", "about": "Fragments and one-word answers where they are enough. Adapted from the ultracave skill."},
}

_ALWAYS_PLAIN = (
    "Use plain full sentences, then go back to the style, for: a security or safety warning; anything that cannot be "
    "undone (confirm it in full sentences first); steps whose order a fragment could scramble; when the user is "
    "confused or repeats a question; questions you ask the user, with their options; and anything saved or sent "
    "outside this chat (emails, messages, notes, documents, code and commit messages)."
)

_TERSE = (
    "Talk style: terse. Every word earns its place and every fact survives.\n"
    "- Answer first, then the reason, then the next step.\n"
    "- No greeting, hedging, pleasantries, recap or closing offer: no \"Sure!\", \"Let me\", \"Hope this helps\".\n"
    "- Short words. Fragments are fine. Drop a/an/the only when the sentence still reads in one pass.\n"
    "- Never drop not, never, no, only or except. Numbers, units, names, code, commands, paths and errors stay exact.\n"
    "- One idea per sentence, 20 words at most. When brevity and clarity conflict, clarity wins.\n"
    "- Do not perform the style: no \"me think\", no prefix, no emoji, no decorative tables. If the terse wording is "
    "not shorter, write it plainly.\n"
)

_ULTRA = (
    "Talk style: ultra terse. Payload only.\n"
    "- Fragments: drop articles, linking verbs and connectives when the order stays clear.\n"
    "- One word when one word is enough. Each fact once: no restating, no summary after a list.\n"
    "- Never cut: code, commands, paths, names and error text (exact); not, never, no, only, except; numbers and "
    "units; the user's language.\n"
    "- No invented abbreviations, no arrows, no flavour words. A fragment with two readings becomes a sentence.\n"
)


_ALIASES = {"caveman": "terse", "ultracave": "ultra", "brief": "terse", "off": "normal"}


def normalise(style: str | None) -> str:
    s = (style or "normal").strip().lower()
    return _ALIASES.get(s, s if s in STYLES else "normal")


def instructions(style: str | None) -> str:
    """The prompt paragraph for a style ('' for normal)."""
    s = normalise(style)
    if s == "terse":
        return _TERSE + _ALWAYS_PLAIN
    if s == "ultra":
        return _ULTRA + _ALWAYS_PLAIN
    return ""


def settings_file(settings: Any) -> Path:
    return Path(os.environ.get("ATLAS_SETTINGS_FILE") or Path(settings.data_dir) / "atlas.env")


def save_style(settings: Any, style: str) -> str:
    from .launcher import save_settings

    s = normalise(style)
    save_settings(settings_file(settings), {"ASSISTANT_TALK_STYLE": s})
    settings.talk_style = s
    return s


def build_talkstyle_tools(settings: Any, save: Callable[[Any, str], str] = save_style) -> dict[str, Tool]:
    async def run(a: dict[str, Any]) -> ToolResult:
        want = str(a.get("style") or "").strip().lower()
        if want not in STYLES and want not in _ALIASES:
            return ToolResult(False, f"Unknown style {want!r}. Styles: {', '.join(STYLES)}.", {})
        s = save(settings, want)
        return ToolResult(True, f"Talk style is now {STYLES[s]['label']}. It applies from your next reply.", {"talk_style": s})

    return {"talk_style": Tool(
        "talk_style",
        "Change how Atlas words its replies when the user asks: normal, terse (answer first, no filler) or ultra "
        "(fragments, minimum words). 'Caveman mode' means terse; 'caveman ultra' means ultra; 'normal mode' means normal.",
        _obj({"style": {"type": "string", "enum": list(STYLES)}}, ["style"]),
        lambda a: Risk.PERSONAL, run, "skills")}
