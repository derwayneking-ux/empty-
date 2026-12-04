"""Clipboard history: kept locally, secrets skipped, searchable, and can be switched off."""

import pytest
from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.clipboard import ClipboardHistory, build_clipboard_tools, looks_secret
from atlas_core.config import Settings
from atlas_core.db import Database
from atlas_core.providers.scripted import ScriptedProvider

H = {"x-atlas-client": "1"}


@pytest.mark.parametrize("text", ["gsk_" + "a1B2" * 8, "sk-ant-api03-" + "x" * 30, "password: hunter2", "4111 1111 1111 1111",
                                  "Tr0ub4dor&3xQ!zz", "-----BEGIN RSA PRIVATE KEY-----\nabc", "api_key=abc123"])
def test_secrets_are_not_kept(text):
    assert looks_secret(text)


@pytest.mark.parametrize("text", ["Meet at 5 by the Savannah", "https://www.youtube.com/watch?v=abcdefghijk", "kia@example.com",
                                  "+1 868 555 1234", "Invoice-2024-11", "def main():\n    pass"])
def test_ordinary_text_is_kept(text):
    assert not looks_secret(text)


async def test_polling_dedupes_and_tools_work(tmp_path):
    db = Database(tmp_path / "a.db")
    feed = iter(["first", "first", "second", "gsk_" + "a1B2" * 8, "first"])
    copied = []

    async def read():
        return next(feed)

    async def copy(t):
        copied.append(t)

    h = ClipboardHistory(db, read)
    for _ in range(5):
        await h.poll_once()
    assert [i["text"] for i in h.items()] == ["first", "second"]  # copying something again moves it to the top
    tools = build_clipboard_tools(h, copy)
    r = await tools["clipboard_history"].run({"query": "sec"})
    assert r.data["items"] == [dict(h.items()[1], n=2)] and "2. " in r.output
    await tools["clipboard_recopy"].run({"n": 2})
    assert copied == ["second"]
    for _ in range(60):
        h.add(f"item {_}")
    assert len(h.items()) == 50
    assert "Cleared 50" in (await tools["clipboard_clear"].run({})).output


def test_switch_off_clears_and_is_saved(tmp_path, monkeypatch):
    env = tmp_path / "atlas.env"
    env.write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws")})
    with TestClient(create_app(s, provider=ScriptedProvider())) as c:
        eng = c.app.state.engine
        eng.clipboard.add("hello")
        assert c.get("/api/clipboard").json()["items"][0]["text"] == "hello"
        r = c.post("/api/clipboard", json={"enabled": False}, headers=H).json()
        assert r["enabled"] is False and r["items"] == []
        assert "ATLAS_CLIPBOARD_HISTORY=off" in env.read_text()
        assert not eng.clipboard.add("x")
        assert {"clipboard_history", "clipboard_recopy", "clipboard_clear"} <= set(eng.tools)
