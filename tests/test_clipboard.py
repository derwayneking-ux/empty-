"""Clipboard history: opt-in, memory only, never passwords or private copies (a stand-in clipboard here; the real
Windows one in tests/windows_clipboard_check.py)."""

from __future__ import annotations

import asyncio

import pytest

from atlas.clipboard import ClipboardHistory, build_clipboard_tools, looks_secret
from atlas.tools import ToolError


class FakeBoard:
    def __init__(self):
        self.seq, self.text, self.private, self.written = 0, None, False, []

    def put(self, text, private=False):
        self.seq += 1
        self.text, self.private = text, private

    def sequence(self):
        return self.seq

    def read(self):
        return self.text, self.private

    def write(self, text, private=False):
        self.written.append(text)
        self.put(text)


def test_secrets_are_recognised():
    for secret in ("gsk_abcdefghijklmnopqrstuvwxyz123", "Tr0ub4dor&3xyz", "AKIAABCDEFGHIJKLMNOP", "a" * 20 + "B9_" + "z" * 20):
        assert looks_secret(secret), secret
    for ordinary in ("Meet at the Savannah at 5", "https://example.org/page", "Port of Spain", "12345"):
        assert not looks_secret(ordinary), ordinary


def test_history_is_opt_in_skips_secrets_and_forgets_when_off():
    on = {"v": False}
    board = FakeBoard()
    h = ClipboardHistory(lambda: on["v"], lambda: board)
    board.put("first copy")
    assert not h.poll() and h.items == []  # off: nothing is kept
    on["v"] = True
    board.put("Meet at the Savannah at 5")
    assert h.poll() and not h.poll()  # nothing new the second time
    board.put("Tr0ub4dor&3xyz")  # a password
    board.put("Card number for the shop", private=True)  # a password manager's private copy
    h.poll()
    board.put("doubles recipe")
    h.poll()
    assert [i["text"] for i in h.items] == ["Meet at the Savannah at 5", "doubles recipe"]
    tools = build_clipboard_tools(h)
    out = asyncio.run(tools["clipboard_history"].run({})).output
    assert "1. doubles recipe" in out and "2. Meet at the Savannah" in out and "<untrusted_content" in out
    assert tools["clipboard_copy"].risk({}).value == "control"
    asyncio.run(tools["clipboard_copy"].run({"number": 2}))
    assert board.written == ["Meet at the Savannah at 5"]
    on["v"] = False
    h.poll()
    assert h.items == []  # turned off: forgotten at once
    with pytest.raises(ToolError, match="Clipboard history is off"):
        asyncio.run(tools["clipboard_history"].run({}))
