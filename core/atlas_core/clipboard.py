"""Clipboard history: the last 50 pieces of text you copied, kept only in Atlas's database on this computer.

Things that look like passwords, keys or card numbers are never kept. The person can switch it off in Settings
(ATLAS_CLIPBOARD_HISTORY=off) or clear it by voice.
"""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections import Counter
from typing import Any, Awaitable, Callable

from .db import Database
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

KEEP = 50
MAX_CHARS = 4000
SECRET_RE = re.compile(
    r"(?i)(\b(sk|pk|rk|gsk|xox[abp]|ghp|gho|github_pat|glpat|AKIA|AIza)[-_][A-Za-z0-9_\-]{8,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|\bpassword\s*[:=]|\bpasswd\b|\bapi[_-]?key\s*[:=]|\bsecret\s*[:=]|\btoken\s*[:=]"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.)")


def _entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values()) if n else 0.0


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for d in reversed(digits):
        x = int(d) * (2 if alt else 1)
        total += x - 9 if x > 9 else x
        alt = not alt
    return total % 10 == 0


def looks_secret(text: str) -> bool:
    t = text.strip()
    if SECRET_RE.search(t):
        return True
    digits = re.sub(r"[ -]", "", t)
    if digits.isdigit() and 13 <= len(digits) <= 19 and _luhn(digits):
        return True  # a card number
    # One long word mixing letters, digits and symbols: probably a password or a key.
    if " " not in t and 12 <= len(t) <= 200 and not t.startswith(("http://", "https://", "www.")) and "@" not in t:
        kinds = sum(bool(re.search(p, t)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
        identifier = re.fullmatch(r"[A-Za-z]+(?:[-_.][A-Za-z0-9]+)+", t)  # Invoice-2024-11, my_file.txt
        if kinds >= 3 and _entropy(t) > 3.5 and not identifier:
            return True
    return False


class ClipboardHistory:
    def __init__(self, db: Database, read: Callable[[], Awaitable[str]] | None = None, enabled: bool = True):
        self.db = db
        self.read = read
        self.enabled = enabled
        self._last = None
        self._task: asyncio.Task | None = None

    def items(self) -> list[dict[str, Any]]:
        return self.db.get_kv("clipboard", []) or []

    def add(self, text: str, at: float | None = None) -> bool:
        if not self.enabled or not text or not text.strip() or looks_secret(text):
            return False
        from .privacy import privacy_on
        if privacy_on(self.db):
            return False  # Privacy Mode: nothing new is kept
        text = text[:MAX_CHARS]
        rest = [i for i in self.items() if i["text"] != text]
        self.db.set_kv("clipboard", [{"text": text, "at": time.time() if at is None else at}, *rest][:KEEP])
        return True

    def clear(self) -> int:
        n = len(self.items())
        self.db.set_kv("clipboard", [])
        return n

    def search(self, query: str = "", limit: int = 10) -> list[dict[str, Any]]:
        q = (query or "").lower().strip()
        out = [dict(i, n=n) for n, i in enumerate(self.items(), 1) if not q or q in i["text"].lower()]
        return out[:limit]

    async def poll_once(self) -> None:
        if not (self.enabled and self.read):
            return
        text = await self.read()
        if text != self._last:
            self._last = text
            self.add(text or "")

    async def loop(self, every: float = 1.5) -> None:
        while True:
            try:
                await self.poll_once()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001, S110 - a locked clipboard is normal; try again next time
                pass
            await asyncio.sleep(every)

    def start(self) -> None:
        if self._task is None and self.enabled and self.read:
            self._task = asyncio.get_running_loop().create_task(self.loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None


def build_clipboard_tools(h: ClipboardHistory, copy: Callable[[str], Awaitable[Any]] | None = None) -> dict[str, Tool]:
    async def history(a: dict[str, Any]) -> ToolResult:
        if not h.enabled:
            return ToolResult(True, "Clipboard history is switched off in Settings.", {"items": []})
        found = h.search(a.get("query", ""), int(a.get("limit", 10) or 10))
        if not found:
            return ToolResult(True, "Nothing matching in the clipboard history.", {"items": []})
        lines = [f"{i['n']}. {time.strftime('%H:%M', time.localtime(i['at']))} {i['text'][:300]}" for i in found]
        return ToolResult(True, "Recently copied (newest first):\n" + "\n".join(lines), {"items": found})

    async def recopy(a: dict[str, Any]) -> ToolResult:
        items = h.items()
        n = int(a.get("n", 0) or 0)
        if not 1 <= n <= len(items):
            raise ToolError(f"Pick a number from 1 to {len(items)} from the clipboard history.")
        if copy is None:
            raise ToolError("Copying needs computer control, which is switched off.")
        await copy(items[n - 1]["text"])
        return ToolResult(True, f"Copied item {n} back to the clipboard.", {"text": items[n - 1]["text"]})

    async def clear(a: dict[str, Any]) -> ToolResult:
        return ToolResult(True, f"Cleared {h.clear()} items from the clipboard history.", {})

    return {
        "clipboard_history": Tool("clipboard_history", "List or search text the user copied recently (newest first). Kept only on this computer.",
                                  _obj({"query": {"type": "string"}, "limit": {"type": "integer"}}, []), lambda a: Risk.READ, history, "everyday"),
        "clipboard_recopy": Tool("clipboard_recopy", "Put an item from the clipboard history back on the clipboard, by its number.",
                                 _obj({"n": {"type": "integer"}}, ["n"]), lambda a: Risk.PERSONAL, recopy, "everyday"),
        "clipboard_clear": Tool("clipboard_clear", "Forget everything in the clipboard history.", _obj({}, []), lambda a: Risk.PERSONAL, clear, "everyday"),
    }
