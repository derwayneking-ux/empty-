"""Counting AI use, cost per task, rate-limit rests, daily limits and the spending cap."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from atlas import llm
from atlas.config import Settings
from atlas.usage import TASK, Usage, install

H = {"x-atlas-client": "1"}


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def fake_brains(monkeypatch, plan, calls):
    async def _complete(provider, key, model, system, history, tools, timeout=300.0):
        calls.append(provider)
        what = plan.get(provider, "ok")
        if isinstance(what, Exception):
            raise what
        return llm.Reply(f"Answer from {provider}.", [], {"role": "assistant", "content": f"Answer from {provider}."},
                         "", 1200, 300)
    monkeypatch.setattr(llm, "_complete", _complete)


def test_every_answer_is_counted_per_day_brain_and_task(tmp_path, monkeypatch):
    s = Settings()
    u = Usage(tmp_path / "usage.json", lambda: s, Clock())
    install(u)
    fake_brains(monkeypatch, {}, [])
    asyncio.run(llm.complete("groq", "k", "m", "", [], []))

    async def mission():
        TASK.set("mission abc: write the report")
        await llm.complete("anthropic", "k", "m", "", [], [])
        await llm.complete("anthropic", "k", "m", "", [], [])
    asyncio.run(mission())
    assert u.day() == {"groq": {"calls": 1, "in": 1200, "out": 300}, "anthropic": {"calls": 2, "in": 2400, "out": 600}}
    assert u.task("chat")["calls"] == 1 and u.task("mission abc: write the report") == {
        "calls": 2, "in": 2400, "out": 600, "brains": ["anthropic"], "last": u.clock()}
    s.prices = {"anthropic": 3.0}
    r = u.report()
    claude = next(b for b in r["today"] if b["provider"] == "anthropic")
    assert claude["cost"] == round(3000 * 3.0 / 1e6, 4) and next(b for b in r["today"] if b["provider"] == "groq")["cost"] is None
    assert [t["task"] for t in r["tasks"]][0] in ("chat", "mission abc: write the report")


def test_a_rate_limited_brain_rests_for_the_time_it_asks(tmp_path, monkeypatch):
    clock = Clock()
    u = Usage(tmp_path / "usage.json", Settings, clock)
    install(u)
    calls = []
    fake_brains(monkeypatch, {"groq": llm.LLMError("The AI service is rate-limiting this key (429). Retry after 30s.")}, calls)
    with pytest.raises(llm.LLMError, match="429"):
        asyncio.run(llm.complete("groq", "k", "m", "", [], []))
    with pytest.raises(llm.LLMError, match="resting after a rate limit"):
        asyncio.run(llm.complete("groq", "k", "m", "", [], []))
    assert calls == ["groq"]  # not asked again while it rests
    clock.t += 31
    with pytest.raises(llm.LLMError, match="429"):
        asyncio.run(llm.complete("groq", "k", "m", "", [], []))
    assert calls == ["groq", "groq"]
    u.rest("groq", "Rate limit reached. Please try again in 1m30.5s.")
    assert u.resting["groq"] - clock.t == 90.5
    u.rest("ollama", "The local AI did not answer (ReadTimeout).")  # not a rate limit: no rest
    assert "ollama" not in u.resting


def test_daily_limits_and_the_spending_cap(tmp_path, monkeypatch):
    s = Settings(daily_limits={"groq": 2}, daily_token_cap=3000)
    u = Usage(tmp_path / "usage.json", lambda: s, Clock())
    install(u)
    fake_brains(monkeypatch, {}, [])
    for _ in range(2):
        asyncio.run(llm.complete("groq", "k", "m", "", [], []))
    with pytest.raises(llm.LLMError, match=r"daily limit you set \(2 requests a day\)"):
        asyncio.run(llm.complete("groq", "k", "m", "", [], []))
    asyncio.run(llm.complete("openai", "k", "m", "", [], []))  # 1500 tokens
    asyncio.run(llm.complete("anthropic", "k", "m", "", [], []))  # 3000: the cap
    with pytest.raises(llm.LLMError, match=r"spending cap for paid brains is reached \(3,000 of 3,000"):
        asyncio.run(llm.complete("openrouter", "k", "m", "", [], []))
    asyncio.run(llm.complete("ollama", "k", "m", "", [], []))  # the local brain is free: never capped
    u.clock.t += 86400  # tomorrow
    assert u.blocked("groq") == "" and u.blocked("anthropic") == ""


def test_a_capped_brain_hands_over_to_a_backup_and_atlas_says_why(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("OLLAMA_ENABLED", "1")
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    calls = []
    fake_brains(monkeypatch, {}, calls)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/settings", headers=H, json={"daily_limits": {"atlantis": 3}}).status_code == 422
        assert c.post("/api/settings", headers=H, json={"daily_token_cap": -1}).status_code == 422
        saved = c.post("/api/settings", headers=H, json={"daily_limits": {"groq": 1}, "prices": {"anthropic": 3}}).json()
        assert saved["daily_limits"] == {"groq": 1} and saved["prices"] == {"anthropic": 3.0}
        assert c.post("/api/chat", headers=H, json={"text": "hello"}).json()["answer"].startswith("Answer from groq.")
        r = c.post("/api/chat", headers=H, json={"text": "hello again"}).json()
        assert calls == ["groq", "ollama"]  # the limited brain was not even asked the second time
        assert r["answer"].startswith("Answer from ollama.")
        assert "did not answer (it reached the daily limit you set)" in r["answer"]
        report = c.get("/api/usage").json()
        groq = next(b for b in report["today"] if b["provider"] == "groq")
        assert groq["calls"] == 1 and groq["blocked"].startswith("it reached the daily limit you set")
        assert report["tasks"][0]["task"] == "chat" and report["tasks"][0]["calls"] == 2
