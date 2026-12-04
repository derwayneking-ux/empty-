"""The free per-minute limit must never leave a spoken request hanging (bug seen on the laptop, 26 Nov:
"check the stock market ... Every AI brain is at this minute's free limit; waiting 30 s").

SIMULATED: Groq is replaced by a fake that enforces Groq's free-tier rule (tokens per minute, per model) on the
real engine and router. Groq's real limits per model are the figures it sends back in x-ratelimit headers."""

from __future__ import annotations

import dataclasses

import httpx
import pytest

from atlas_core.config import Settings
from atlas_core.context import estimate_tokens
from atlas_core.db import Database
from atlas_core.engine import Engine
from atlas_core.providers import ModelRouter
from atlas_core.providers.base import LLMResponse, Message, ProviderError, ToolCall
from atlas_core.providers.openai_chat import OpenAIChatProvider
from atlas_core.security import AuditLog, Redactor
from atlas_core.tools import ToolResult
from atlas_core.toolpick import groups_for

STOCK_Q = "check the stock market for me and tell me what's the best stock to buy today"


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.waited = 0.0

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.waited += s
        self.t += s


class FreeGroq:
    """Tokens per minute per model, like Groq's free tier. Answers like a model that looks up two quotes, then answers."""

    name = "groq"

    def __init__(self, clock, tpm):
        self.clock, self.tpm, self.win, self.calls = clock, tpm, {}, []

    async def list_models(self):
        return list(self.tpm)

    async def complete(self, messages, *, model, tools=None, json_mode=False, on_text=None, **kw):
        if model not in self.tpm:
            raise ProviderError(f"The model `{model}` does not exist", status=404)
        need = estimate_tokens(messages, tools) + 300
        q = [(t, n) for t, n in self.win.get(model, []) if self.clock.t - t < 60]
        used = sum(n for _, n in q)
        if used + need > self.tpm[model]:
            raise ProviderError(f"Rate limit reached for model `{model}` on tokens per minute (TPM): Limit {self.tpm[model]}, "
                                f"Used {used}, Requested {need}.", status=429, retry_after=60 - (self.clock.t - q[0][0]))
        self.win[model] = q + [(self.clock.t, need)]
        self.calls.append((model, need, [t.name for t in tools or []]))
        self.clock.t += 1.5
        hdr = {"limit_tokens_per_minute": self.tpm[model]}
        if json_mode:
            return LLMResponse('{"complete": true, "issues": []}', [], model, "groq", hdr)
        done = sum(1 for m in messages if m.role == "tool")
        if tools and done < 2:
            name = ["S&P 500", "Nasdaq"][done]
            return LLMResponse("", [ToolCall(f"c{done}", "stock_quote", {"name": name}, "{}")], model, "groq", hdr)
        return LLMResponse("The S&P 500 is up 0.4% and the Nasdaq up 0.9% today.", [], model, "groq", hdr)


def _engine(tmp_path, tpm):
    (tmp_path / "ws").mkdir(exist_ok=True)
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws"),
                           "ASSISTANT_READ_ROOTS": str(tmp_path), "GROQ_API_KEY": "gsk_" + "x" * 40})
    clock = Clock()
    router = ModelRouter(s, clock=clock, sleep=clock.sleep)
    fake = FreeGroq(clock, tpm)
    router.adapter = lambda name: fake
    db = Database(s.db_path)
    eng = Engine(s, db, AuditLog(db, Redactor([])), router)

    async def quote(a):
        return ToolResult(True, f"{a['name']}: 6,100.25 (+0.4%), delayed 15 minutes", {})
    eng.tools["stock_quote"] = dataclasses.replace(eng.tools["stock_quote"], run=quote)
    return eng, fake, clock, db


def test_a_stock_question_no_longer_drags_in_the_browser_calendar_and_lists_tools():
    # Before: "stock", "today" and "buy" added 12 browser tools, the calendar and the shopping list: ~3,400 tokens of tools.
    assert groups_for(STOCK_Q) == {"finance"}


@pytest.mark.asyncio
async def test_stock_question_answers_without_waiting_on_groqs_free_models(tmp_path):
    eng, fake, clock, db = _engine(tmp_path, {"openai/gpt-oss-20b": 8000, "openai/gpt-oss-120b": 8000,
                                              "meta-llama/llama-4-scout-17b-16e-instruct": 30000})
    try:
        for q in (STOCK_Q, "what's Apple stock doing", "how is bitcoin today"):
            run = await eng.wait(eng.submit(q, mode="auto"), timeout=30)
            assert run["status"] == "completed" and "S&P 500" in run["result"]
        assert clock.waited == 0  # three questions in a row, no "waiting 30 s"
        assert max(n for _, n, _ in fake.calls) < 3500  # was 4,200-5,100 tokens a call
        assert all("browser_open" not in tools for _, _, tools in fake.calls)
    finally:
        db.close()


@pytest.mark.asyncio
async def test_with_one_small_model_it_still_answers_from_what_it_found(tmp_path):
    eng, fake, clock, db = _engine(tmp_path, {"openai/gpt-oss-20b": 5000})
    seen = eng.subscribe()
    try:
        run = await eng.wait(eng.submit(STOCK_Q, mode="auto"), timeout=30)
        assert run["status"] == "completed"  # not "paused" and not stuck thinking
        assert "S&P 500: 6,100.25" in run["result"] and "per-minute limit" in run["result"]
        assert clock.waited <= 21  # at most a short wait, once results were in hand
        said = []
        while not seen.empty():
            e = seen.get_nowait()
            if e["type"] == "speech":
                said.append(e["text"])
        assert sum("allowance is refilling" in t for t in said) <= 1  # told once, out loud, if it had to wait
    finally:
        db.close()


@pytest.mark.asyncio
async def test_a_busy_checker_never_holds_back_a_written_answer(tmp_path):
    eng, fake, clock, db = _engine(tmp_path, {"openai/gpt-oss-20b": 8000})
    real = fake.complete

    async def no_checker(messages, **kw):
        if kw.get("json_mode") and "Draft answer:" in messages[-1].content:  # the checker, not the planner
            raise ProviderError("Rate limit reached for model on tokens per minute (TPM)", status=429, retry_after=55)
        return await real(messages, **kw)
    fake.complete = no_checker
    try:
        run = await eng.wait(eng.submit(STOCK_Q, mode="deep"), timeout=30)  # deep mode double-checks its answers
        assert run["status"] == "completed" and run["result"].startswith("The S&P 500 is up")
        assert "not double-checked" in run["verification"]["reason"]
    finally:
        db.close()


@pytest.mark.asyncio
async def test_router_paces_each_model_by_the_limit_groq_reports(tmp_path):
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path),
                           "GROQ_API_KEY": "gsk_" + "x" * 40, "GROQ_FALLBACK_MODELS": "none"})
    clock = Clock()
    r = ModelRouter(s, clock=clock, sleep=clock.sleep)
    fake = FreeGroq(clock, {"openai/gpt-oss-20b": 30000})
    r.adapter = lambda name: fake
    assert r.budget_for("groq", "openai/gpt-oss-20b") == 8000  # the configured guess, before Groq has said
    await r.complete("fast", [Message("user", "hi")])
    assert r.budget_for("groq", "openai/gpt-oss-20b") == 30000


@pytest.mark.asyncio
async def test_rate_limit_headers_are_read_from_groq_answers():
    def handle(req):
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": "hi"}}]},
                              headers={"x-ratelimit-limit-tokens": "30000", "x-ratelimit-remaining-tokens": "1200",
                                       "x-ratelimit-reset-tokens": "7.66s"})
    p = OpenAIChatProvider("groq", "https://api.groq.com/openai/v1", "k", transport=httpx.MockTransport(handle))
    resp = await p.complete([Message("user", "hi")], model="m")
    assert resp.usage["limit_tokens_per_minute"] == 30000 and resp.usage["remaining_tokens"] == 1200
    assert resp.usage["tokens_reset_ms"] == 7660
