"""Instant commands: a few things Atlas does at once, without asking an AI (no thinking delay, works offline).

Only short, exact phrasings are recognised, so an ordinary request is never mistaken for one: "what time is it",
"what's the date", "stop everything", "new conversation", "open settings" (and the other pages). Anything else goes
to the AI as usual.
"""

from __future__ import annotations

import re
from datetime import datetime

PAGES = {"home": "home", "chat": "chat", "missions": "missions", "permissions": "approvals", "approvals": "approvals",
         "mcp": "mcp", "mcp servers": "mcp", "memory": "memory", "capabilities": "capabilities",
         "activity": "activity", "activity log": "activity", "log": "activity", "settings": "settings"}
_LEAD = re.compile(r"^(?:(?:hey|ok|okay)\s+)?(?:atlas|jarvis)?[\s,]*(?:please\s+)?|(?:\s+please)$")


def _clean(text: str) -> str:
    t = re.sub(r"[^\w\s']", " ", text.lower())
    t = " ".join(t.split())
    for _ in range(2):
        t = _LEAD.sub("", t).strip()
    return t


def command(text: str, now: datetime | None = None) -> dict[str, str] | None:
    """{"kind": ..., "answer": ..., ["page": ...]} for an instant command, or None."""
    t = _clean(text)
    if len(t) > 40:
        return None
    now = now or datetime.now()
    if re.fullmatch(r"(?:what(?:'s| is) the time|what time is it|time|the time|what time is it now)", t):
        return {"kind": "time", "answer": f"It's {now:%H:%M} ({now:%I:%M %p}).".replace("(0", "(")}
    if re.fullmatch(r"(?:what(?:'s| is) the date|what(?:'s| is) today's date|what day is it|what(?:'s| is) today|"
                    r"date|today's date)", t):
        return {"kind": "date", "answer": f"Today is {now:%A %d %B %Y}."}
    if re.fullmatch(r"(?:stop everything|stop all|panic|emergency stop|stop it all)", t):
        return {"kind": "stop", "answer": "Stopped everything: no mission, tool or watch runs until you unlock Atlas."}
    if re.fullmatch(r"(?:new conversation|start over|new chat|clear the chat|fresh start)", t):
        return {"kind": "reset", "answer": "New conversation. The last one is kept, and you can search it."}
    m = re.fullmatch(r"(?:open|go to|show me|show)\s+(?:the\s+)?(.+?)(?:\s+page)?", t)
    if m and m.group(1) in PAGES:
        return {"kind": "page", "answer": f"Opening {m.group(1).title()}.", "page": PAGES[m.group(1)]}
    return None
