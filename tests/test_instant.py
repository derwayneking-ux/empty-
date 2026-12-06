"""Instant commands: done at once with no AI, and never mistaken for an ordinary request."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient

from atlas import llm
from atlas.instant import command

H = {"x-atlas-client": "1"}
NOW = datetime(2026, 12, 7, 14, 5)


def test_only_short_exact_phrasings():
    assert command("What time is it?", NOW)["answer"] == "It's 14:05 (2:05 PM)."
    assert command("hey atlas, what's the date", NOW)["answer"] == "Today is Monday 07 December 2026."
    assert command("Stop everything!")["kind"] == "stop"
    assert command("Atlas please open settings")["page"] == "settings"
    assert command("go to the activity log")["page"] == "activity"
    assert command("New conversation")["kind"] == "reset"
    for ordinary in ("what time is it in Tokyo", "stop everything I'm doing and write a poem", "open settings.json",
                     "remind me what time the meeting is", "what's the date of carnival 2027", "show me my files"):
        assert command(ordinary) is None, ordinary


def test_instant_commands_do_not_ask_an_ai(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    asked = []

    async def complete(*a, **k):
        asked.append(a)
        return llm.Reply("from the AI", [], {"role": "assistant", "content": "from the AI"})

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        r = c.post("/api/chat", headers=H, json={"text": "what time is it"}).json()  # works with no AI key at all
        assert r["instant"] == "time" and r["answer"].startswith("It's ") and r["brain"]["provider"] == "atlas"
        assert c.post("/api/chat", headers=H, json={"text": "open memory"}).json()["page"] == "memory"
        assert [m["role"] for m in c.get("/api/chat").json()["messages"]][-4:] == ["user", "assistant", "user", "assistant"]
        r = c.post("/api/chat", headers=H, json={"text": "stop everything"}).json()
        assert r["instant"] == "stop" and c.get("/api/health").json()["stopped"] is True
        assert asked == []
