"""Phase A: smaller tool lists per call, fallback between brains, and the call log."""

from __future__ import annotations

import json

import pytest

from atlas_core.config import Settings
from atlas_core.db import Database
from atlas_core.engine import Engine
from atlas_core.providers import ModelRouter
from atlas_core.providers.base import LLMResponse, Message, ProviderError
from atlas_core.providers.scripted import ScriptedProvider
from atlas_core.security import AuditLog, Redactor
from atlas_core.toolpick import groups_for


class Fake:
    def __init__(self, name: str, fail: ProviderError | None = None):
        self.name = name
        self.fail = fail
        self.calls = 0

    async def complete(self, messages, *, model, tools=None, temperature=0.3, json_mode=False):
        self.calls += 1
        if self.fail:
            raise self.fail
        return LLMResponse("hello", [], model, self.name, {"prompt_tokens": 120, "completion_tokens": 7})


def _router(tmp_path, extra_env=None, **adapters) -> ModelRouter:
    extra_env = extra_env or {}
    env = {"ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "ASSISTANT_DATA_DIR": str(tmp_path / "data"),
           "GROQ_API_KEY": "gsk_test_aaaaaaaaaaaaaaaaaaaaaaaa", "OPENROUTER_API_KEY": "sk-or-test-aaaaaaaaaaaaaaaaaaaa",
           "GROQ_FALLBACK_MODELS": "none", **extra_env}
    r = ModelRouter(Settings.from_env(env))
    r._adapters.update(adapters)
    return r


@pytest.mark.asyncio
async def test_busy_provider_falls_back_and_cools(tmp_path):
    groq = Fake("groq", ProviderError("groq: HTTP 429: rate limit", status=429, retryable=True, retry_after=40))
    other = Fake("openrouter")
    r = _router(tmp_path, groq=groq, openrouter=other)
    resp = await r.complete("fast", [Message("user", "hi")], purpose="test")
    assert resp.provider == "openrouter" and groq.calls == 1
    # While Groq cools down, the next call goes straight to the provider that answered.
    await r.complete("fast", [Message("user", "again")])
    assert groq.calls == 1 and other.calls == 2
    u = r.usage()
    assert "groq:openai/gpt-oss-20b" in u["cooling"] and u["cooling_why"]["groq:openai/gpt-oss-20b"] == "rate_minute"
    assert u["totals"]["groq"]["failed"] == 1 and u["totals"]["openrouter"]["tokens_in"] == 240
    assert u["calls"][0]["provider"] == "openrouter" and u["calls"][1]["fell_back"] is True


@pytest.mark.asyncio
async def test_request_too_large_tries_next_provider(tmp_path):
    groq = Fake("groq", ProviderError("groq: HTTP 413: Request too large on tokens per minute", status=413))
    other = Fake("openrouter")
    r = _router(tmp_path, groq=groq, openrouter=other)
    assert (await r.complete("reasoning", [Message("user", "x")])).provider == "openrouter"
    assert "groq" not in r.usage()["cooling"]  # too big for one call is not "busy"


@pytest.mark.asyncio
async def test_last_provider_error_is_raised(tmp_path):
    groq = Fake("groq", ProviderError("groq: HTTP 500", status=500, retryable=True))
    other = Fake("openrouter", ProviderError("openrouter: key refused", status=401))
    r = _router(tmp_path, groq=groq, openrouter=other)
    with pytest.raises(ProviderError, match="openrouter .*refused the key"):
        await r.complete("fast", [Message("user", "x")])


@pytest.mark.parametrize("text, wanted, unwanted", [
    ("play some Usher", {"everyday"}, {"browser", "files"}),
    ("set a timer for 10 minutes", {"everyday"}, {"computer"}),
    ("what's on my calendar tomorrow", {"calendar"}, {"browser"}),
    ("open Notepad and type hello", {"computer"}, {"email"}),
    ("summarise https://example.com/a", {"web"}, {"computer"}),
    ("what's the latest news on Nvidia stock", {"finance", "daily"}, {"files", "browser"}),  # web_research is always offered
    ("check the stock market for me and tell me what's the best stock to buy today", {"finance"}, {"browser", "calendar", "lists"}),
    ("log in to my bank website", {"browser"}, {"finance"}),
    ("call Mom", {"personal"}, {"browser"}),
])
def test_groups_for_everyday_requests(text, wanted, unwanted):
    g = groups_for(text)
    assert wanted <= g and not (unwanted & g)


@pytest.mark.asyncio
async def test_engine_offers_a_small_tool_list_and_can_add_more(tmp_path):
    env = {"ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "ASSISTANT_DATA_DIR": str(tmp_path / "data"),
           "ASSISTANT_COMPUTER_CONTROL": "0", "ASSISTANT_BROWSER": "0"}
    s = Settings.from_env(env)
    script = ScriptedProvider()
    db = Database(s.db_path)
    e = Engine(s, db, AuditLog(db, Redactor([])), ModelRouter(s, override=script))
    full = len(json.dumps([t.spec().__dict__ for t in e.tools.values()]))
    rid = e.submit("what time is it", mode="fast")
    await e.wait(rid, timeout=10)
    offered = script.calls[-1]["tools"]
    assert "more_tools" in offered and "current_time" in offered
    assert "fs_delete" not in offered and "email_send" not in offered
    small = len(json.dumps([e.tools[n].spec().__dict__ for n in offered]))
    assert small < full / 3

    # The model asks for a group it wasn't given; the next step offers it.
    run = db.get_run(rid)
    state = run["state"]
    out = await e.tools["more_tools"].run({"groups": ["email", "nonsense"]})
    assert out.ok and out.data["add_groups"] == ["email"] and "Not available: nonsense" in out.output
    from atlas_core.providers.base import ToolCall
    from atlas_core.security import Risk
    await e._execute(rid, ToolCall("c1", "more_tools", {"groups": ["email"]}), Risk.READ, False, state)
    assert "email" in state["tool_groups"]
    assert "email_send" in [t.name for t in e._offered({"objective": "x", "mode": "fast", "state": state})]


def test_brains_endpoint(tmp_path, monkeypatch):
    import time as _t
    from fastapi.testclient import TestClient
    from atlas_core.api import create_app
    (tmp_path / "atlas.env").write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(tmp_path / "atlas.env"))
    env = {"ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "ASSISTANT_DATA_DIR": str(tmp_path / "data"),
           "ASSISTANT_COMPUTER_CONTROL": "0", "ASSISTANT_BROWSER": "0"}
    with TestClient(create_app(Settings.from_env(env), provider=ScriptedProvider())) as c:
        rid = c.post("/api/runs", json={"objective": "what time is it", "mode": "fast"}, headers={"x-atlas-client": "1"}).json()["run_id"]
        for _ in range(50):
            if c.get(f"/api/runs/{rid}").json()["status"] in ("completed", "failed"):
                break
            _t.sleep(0.1)
        body = c.get("/api/brains").json()
        assert set(body) == {"calls", "totals", "cooling", "cooling_why", "retired"}
        assert body["calls"] and body["calls"][0]["purpose"] == "act"
