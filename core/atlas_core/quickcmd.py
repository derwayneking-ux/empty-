"""Quick commands: simple everyday requests answered on this computer, with no AI call.

"Set a timer for 5 minutes", "what time is it", "pause the music", "add milk and bread to the shopping list"...
These run straight away, so they work when the internet is down, when every brain is resting, and in Privacy Mode,
and they don't use any of the free AI allowance.

Only whole sentences that match a pattern exactly are taken; anything else goes to a brain as usual. The tool's own
risk still goes through the approval policy, so nothing here can skip an approval.
"""

from __future__ import annotations

import re
from typing import Any

NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45, "sixty": 60,
             "half an": 0.5, "half a": 0.5}
UNIT = {"second": "seconds", "sec": "seconds", "minute": "minutes", "min": "minutes", "hour": "hours", "hr": "hours"}

_PLEASE = r"(?:(?:hey |ok |okay )?(?:atlas|jarvis)[,!]?\s+)?(?:please\s+|can you\s+|could you\s+)?"
_END = r"(?:\s+please)?[.!?]*$"


def _num(s: str) -> float | None:
    s = s.strip().lower()
    if s in NUM_WORDS:
        return float(NUM_WORDS[s])
    try:
        return float(s)
    except ValueError:
        return None


def _items(s: str) -> list[str]:
    parts = re.split(r"\s*(?:,|\band\b|&)\s*", s.strip())
    return [p.strip() for p in parts if p.strip()]


def _timer(m: re.Match[str]) -> tuple[str, dict[str, Any]] | None:
    n = _num(m.group("n"))
    if n is None or n <= 0:
        return None
    unit = UNIT[m.group("u").lower().rstrip("s")]
    args: dict[str, Any] = {unit: n}
    if m.group("label"):
        args["label"] = m.group("label").strip().capitalize()
    return "timer_set", args


PATTERNS: list[tuple[re.Pattern[str], Any]] = [
    (re.compile(_PLEASE + r"(?:set|start) (?:a |an )?timer (?:for )?(?P<n>[\w-]+(?: an| a)?) (?P<u>sec(?:ond)?s?|min(?:ute)?s?|h(?:ou)?rs?)"
                r"(?: (?:for|called|named) (?:the )?(?P<label>[\w' -]{1,40}))?" + _END, re.I), _timer),
    (re.compile(_PLEASE + r"(?:what(?:'s| is) the time|what time is it|what(?:'s| is) (?:the date|today'?s date)|"
                r"what day is (?:it|today))(?: now| today)?" + _END, re.I), lambda m: ("current_time", {})),
    (re.compile(_PLEASE + r"(?:cancel|stop|clear) (?:all (?:the |my )?timers|(?:the|my) timers?)" + _END, re.I),
     lambda m: ("timer_cancel", {"which": "all"})),
    (re.compile(_PLEASE + r"(?:how (?:long|much time) is left(?: on (?:the|my) timers?)?|list (?:my |the )?timers|"
                r"(?:show|what are) (?:my|the) timers)" + _END, re.I), lambda m: ("timer_list", {})),
    (re.compile(_PLEASE + r"(?P<a>pause|resume|play|stop|skip|next|previous|mute|unmute)(?: (?:the|this))?"
                r"(?: (?:music|song|track|video|playback))?" + _END, re.I),
     lambda m: ("media_control", {"action": {"pause": "play_pause", "resume": "play_pause", "play": "play_pause", "stop": "stop",
                                             "skip": "next", "next": "next", "previous": "previous", "mute": "mute",
                                             "unmute": "mute"}[m.group("a").lower()]})),
    (re.compile(_PLEASE + r"(?:turn (?:the )?volume (?P<d>up|down)|volume (?P<d2>up|down)|(?P<d3>louder|quieter))" + _END, re.I),
     lambda m: ("media_control", {"action": "volume_up" if (m.group("d") or m.group("d2") or m.group("d3")).lower() in ("up", "louder")
                                  else "volume_down", "times": 3})),
    (re.compile(_PLEASE + r"add (?P<items>.{1,120}?) to (?:the |my )?(?P<list>[\w-]{1,30}) list" + _END, re.I),
     lambda m: ("list_add", {"items": _items(m.group("items")), "list": m.group("list").lower()})),
    (re.compile(_PLEASE + r"(?:show|read|what(?:'s| is) on) (?:me )?(?:the |my )?(?P<list>[\w-]{1,30}) list" + _END, re.I),
     lambda m: ("list_show", {"list": m.group("list").lower()})),
]


def match(text: str) -> tuple[str, dict[str, Any]] | None:
    """(tool name, arguments) when the whole request is a quick command, else None."""
    t = " ".join((text or "").split())
    if not t or len(t) > 160:
        return None
    for rx, build in PATTERNS:
        m = rx.match(t)
        if m:
            out = build(m)
            if out:
                return out
    return None
