"""Clipboard history (Windows): the last texts you copied, to find and copy again.

Off unless you turn it on in Settings. Kept in memory only, never written to disk, and forgotten when Atlas stops.
Left out: anything a password manager marks as private (the standard "exclude from clipboard history" flag), and
text that looks like a password, key or token.
"""

from __future__ import annotations

import re
import sys
import time
from typing import Any, Callable

from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

KEEP = 50
CF_UNICODETEXT = 13


def looks_secret(text: str) -> bool:
    t = text.strip()
    if re.fullmatch(r"(?:sk|gsk|pk|rk|ghp|gho|xox[abp]|AKIA|AIza)[-_A-Za-z0-9]{12,}", t):
        return True  # a known kind of API key
    if " " not in t and 12 <= len(t) <= 128 and re.search(r"[a-z]", t) and re.search(r"[A-Z]", t) and re.search(r"\d", t) \
            and re.search(r"[^A-Za-z0-9]", t):
        return True  # one word mixing cases, digits and symbols: a password
    return bool(re.fullmatch(r"[A-Za-z0-9+/=_-]{32,}", t))  # a long token


class Win32Clipboard:
    """The Windows clipboard through the plain Win32 calls."""

    def __init__(self):
        if sys.platform != "win32":
            raise ToolError("Clipboard history works on Windows.")
        import ctypes
        from ctypes import wintypes

        self.ct, self.wt = ctypes, wintypes
        self.u = ctypes.windll.user32
        self.k = ctypes.windll.kernel32
        self.u.GetClipboardData.restype = wintypes.HANDLE
        self.k.GlobalLock.restype = ctypes.c_void_p
        self.k.GlobalLock.argtypes = [wintypes.HGLOBAL]
        self.k.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        self.k.GlobalAlloc.restype = wintypes.HGLOBAL
        self.u.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        self.u.SetClipboardData.restype = wintypes.HANDLE
        self.exclude = self.u.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")

    def sequence(self) -> int:
        return int(self.u.GetClipboardSequenceNumber())

    def _open(self) -> None:
        for _ in range(10):
            if self.u.OpenClipboard(None):
                return
            time.sleep(0.05)
        raise ToolError("Another app is holding the clipboard; try again.")

    def read(self) -> tuple[str | None, bool]:
        """(text or None, private?)."""
        self._open()
        try:
            private = bool(self.u.IsClipboardFormatAvailable(self.exclude))
            if not self.u.IsClipboardFormatAvailable(CF_UNICODETEXT):
                return None, private
            h = self.u.GetClipboardData(CF_UNICODETEXT)
            if not h:
                return None, private
            p = self.k.GlobalLock(h)
            try:
                return self.ct.wstring_at(p), private
            finally:
                self.k.GlobalUnlock(h)
        finally:
            self.u.CloseClipboard()

    def write(self, text: str, private: bool = False) -> None:
        data = self.ct.create_unicode_buffer(text)
        size = self.ct.sizeof(data)
        h = self.k.GlobalAlloc(0x0002, size)  # GMEM_MOVEABLE
        p = self.k.GlobalLock(h)
        self.ct.memmove(p, data, size)
        self.k.GlobalUnlock(h)
        self._open()
        try:
            self.u.EmptyClipboard()
            self.u.SetClipboardData(CF_UNICODETEXT, h)
            if private:
                h2 = self.k.GlobalAlloc(0x0002, 4)
                self.u.SetClipboardData(self.exclude, h2)
        finally:
            self.u.CloseClipboard()


class ClipboardHistory:
    def __init__(self, enabled: Callable[[], bool], board: Callable[[], Any] = Win32Clipboard):
        self.enabled, self._board, self.board = enabled, board, None
        self.items: list[dict[str, Any]] = []
        self.last_seq = -1
        self.skipped = 0

    def _get(self):
        if self.board is None:
            self.board = self._board()
        return self.board

    def poll(self) -> bool:
        """Look once; returns True when something new was kept."""
        if not self.enabled():
            self.items.clear()  # turned off: forget everything at once
            return False
        b = self._get()
        seq = b.sequence()
        if seq == self.last_seq:
            return False
        self.last_seq = seq
        text, private = b.read()
        if not text or not text.strip():
            return False
        if private or looks_secret(text):
            self.skipped += 1
            return False
        text = text[:20000]
        self.items = [i for i in self.items if i["text"] != text] + [{"text": text, "at": time.time()}]
        self.items = self.items[-KEEP:]
        return True

    def copy(self, text: str) -> None:
        self._get().write(text)


def build_clipboard_tools(history: ClipboardHistory) -> dict[str, Tool]:
    s = {"type": "string"}

    async def show(a):
        if not history.enabled():
            raise ToolError("Clipboard history is off. Turn it on in Settings (it stays in memory only).")
        history.poll()
        q = str(a.get("search") or "").lower()
        items = [i for i in reversed(history.items) if not q or q in i["text"].lower()][: int(a.get("count") or 10)]
        if not items:
            return ToolResult(True, "Nothing in the clipboard history" + (f" matching '{q}'." if q else " yet."))
        text = "\n".join(f"{n}. {i['text'][:300]}" + ("…" if len(i["text"]) > 300 else "") for n, i in enumerate(items, 1))
        return ToolResult(True, wrap_untrusted("clipboard history", text).render()
                          + ("\n(Passwords and private copies are never kept.)" if history.skipped else ""))

    async def copy(a):
        text = str(a.get("text") or "")
        if not text and a.get("number"):
            items = list(reversed(history.items))
            n = int(a["number"])
            if not 1 <= n <= len(items):
                raise ToolError("There is no such item in the clipboard history.")
            text = items[n - 1]["text"]
        if not text:
            raise ToolError("What should go on the clipboard?")
        history.copy(text[:100000])
        return ToolResult(True, f"On the clipboard now ({len(text)} characters): paste it with Ctrl+V.")

    return {
        "clipboard_history": Tool("clipboard_history", "The texts the user copied lately (when clipboard history is "
                                  "on), newest first; optional search word.",
                                  _obj({"search": s, "count": {"type": "integer"}}, []), lambda a: Risk.READ, show),
        "clipboard_copy": Tool("clipboard_copy", "Put text on the clipboard, or item number N from the clipboard "
                               "history, for the user to paste.", _obj({"text": s, "number": {"type": "integer"}}, []),
                               lambda a: Risk.CONTROL, copy),
    }
