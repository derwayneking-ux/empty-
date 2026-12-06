"""How Atlas words its replies: normal, terse, ultra terse, or teaching as it goes.

The terse and ultra styles are adapted from the caveman and ultracave skills by Julius Brussee
(https://github.com/JuliusBrussee/caveman, Apache-2.0), rewritten for a personal assistant with the safety exceptions
kept. "Caveman" is a trademark of Julius Brussee; Atlas names these styles after what they do.
"""

from __future__ import annotations

STYLES: dict[str, dict[str, str]] = {
    "normal": {"label": "Normal", "about": "Atlas's usual warm, concise replies."},
    "terse": {"label": "Terse", "about": "Answer first, no filler, every fact kept. Adapted from the caveman skill."},
    "ultra": {"label": "Ultra terse", "about": "Fragments and one-word answers where they are enough. Adapted from the ultracave skill."},
    "teach": {"label": "Teach me", "about": "Explains how and why, so you can do it yourself next time."},
}

_TEACH = (
    "Talk style: teach me. The user wants to learn, not only to get the result.\n"
    "- After doing or answering, explain briefly how it works and why you did it that way.\n"
    "- When the user could do it themselves, end with 'Next time, you can:' and the steps (keys, menus, commands).\n"
    "- Define a technical word the first time you use it, in a few plain words.\n"
    "- Check understanding with at most one short question when the topic is new to them; never quiz.\n"
    "- Keep it friendly and short: a lesson of a few lines, not a lecture.\n"
)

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
    if s == "teach":
        return _TEACH
    return ""
