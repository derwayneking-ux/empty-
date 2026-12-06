"""The offline switch, the speed profile and private conversations."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from atlas import brains, llm
from atlas.config import Settings

H = {"x-atlas-client": "1"}


def test_routing_follows_the_speed_profile_and_the_offline_switch(monkeypatch):
    for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OLLAMA_ENABLED"):
        monkeypatch.setenv(k, "gsk_" + "x" * 20 if k == "GROQ_API_KEY" else "sk-ant-" + "y" * 20 if k == "ANTHROPIC_API_KEY" else "1")
    s = Settings()
    assert brains.route(s, "hi") == "groq"  # balanced: a quick question goes to the quick brain
    s.speed = "best"
    assert brains.route(s, "hi") == "anthropic" and brains.backups(s, "hi", "anthropic") == ["anthropic", "groq", "ollama"]
    s.speed = "fast"
    assert brains.route(s, "Analyse the pros and cons of solar power in depth") == "groq"
    s.offline = True
    assert brains.route(s, "hi") == "ollama" and brains.backups(s, "hi", "ollama") == ["ollama"]
    monkeypatch.delenv("OLLAMA_ENABLED")
    assert brains.route(Settings(offline=True), "hi") is None


def test_offline_and_private_in_the_app(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("OLLAMA_ENABLED", "1")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    asked = []

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        asked.append(provider)
        if history[-1].get("role") == "tool":
            return llm.Reply("ok: " + str(history[-1]["content"])[:80], [], {"role": "assistant", "content": "ok"})
        name, args = ("weather", {"place": "Arima"}) if "weather" in history[-1]["content"] else ("memory_save", {"fact": "secret plan"})
        return llm.Reply("", [llm.ToolCall("c1", name, args)], {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]})

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/settings", headers=H, json={"offline": True})
        r = c.post("/api/chat", headers=H, json={"text": "weather in Arima?"}).json()
        assert set(asked) == {"ollama"} and "offline" in r["answer"] and c.get("/api/approvals").json() == []
        c.post("/api/settings", headers=H, json={"offline": False, "private_chat": True})
        c.post("/api/chat", headers=H, json={"text": "remember my secret plan"})
        assert c.get("/api/memory").json()["items"] == []  # nothing remembered
        assert not (tmp_path / "data" / "conversation.json").exists()  # nothing kept on disk
        c.post("/api/settings", headers=H, json={"private_chat": False})
        assert c.get("/api/chat").json()["messages"] == []  # the private conversation is gone
        archived = " ".join(f.read_text(encoding="utf-8") for f in (tmp_path / "data" / "conversations").glob("*.json"))
        assert "weather in Arima" in archived and "secret plan" not in archived  # the private one is not archived
        assert c.post("/api/settings", headers=H, json={"speed": "turbo"}).status_code == 422


def test_reply_language(tmp_path, monkeypatch):
    from atlas.agent import system_prompt
    from atlas.server import create_app

    assert "Always reply in" not in system_prompt(Settings())
    assert "Always reply in Spanish" in system_prompt(Settings(reply_language="Spanish"))
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/settings", headers=H, json={"reply_language": "Klingon"}).status_code == 422
        r = c.post("/api/settings", headers=H, json={"reply_language": "Haitian Creole"}).json()
        assert r["reply_language"] == "Haitian Creole" and r["languages"]["Haitian Creole"] == "ht-HT"
        assert c.post("/api/settings", headers=H, json={"reply_language": ""}).json()["reply_language"] == ""
