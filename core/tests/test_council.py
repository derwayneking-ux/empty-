"""Atlas Council: different brains debate, each seat pinned to its own brain, honest notes when they can't."""

from __future__ import annotations

import pytest

from atlas_core import council
from atlas_core.config import Settings
from atlas_core.providers import ModelRouter
from atlas_core.providers.base import LLMResponse, ProviderError
from atlas_core.toolpick import groups_for


class Brain:
    """A provider double that answers per model and records what each model was sent."""

    def __init__(self, name: str, answers: dict[str, str] | None = None, fail: dict[str, ProviderError] | None = None):
        self.name, self.answers, self.fail = name, answers or {}, fail or {}
        self.sent: list[tuple[str, list]] = []

    async def complete(self, messages, *, model, tools=None, temperature=0.3, json_mode=False):
        self.sent.append((model, messages))
        if model in self.fail:
            raise self.fail[model]
        system = messages[0].content
        if system.startswith("You are the judge"):
            return LLMResponse("## Recommendation\nUse SQLite.\n\n## Key tradeoffs\n- a\n\n## Strongest disagreement\nB vs C",
                               [], model, self.name, {"prompt_tokens": 50})
        rnd = "r2" if "round 2" in system else "r1"
        return LLMResponse(f"{self.answers.get(model, model)} {rnd}", [], model, self.name, {"prompt_tokens": 40})


def _router(tmp_path, groq_models="openai/gpt-oss-120b,meta-llama/llama-4-scout", **adapters) -> ModelRouter:
    env = {"ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "ASSISTANT_DATA_DIR": str(tmp_path / "data"),
           "GROQ_API_KEY": "gsk_test_aaaaaaaaaaaaaaaaaaaaaaaa", "OPENROUTER_API_KEY": "sk-or-test-aaaaaaaaaaaaaaaaaaaa",
           "GROQ_FALLBACK_MODELS": groq_models}
    r = ModelRouter(Settings.from_env(env))
    r._adapters.update(adapters)
    for name in adapters:
        r._discovered[name] = None  # no network discovery in tests
    return r


def test_seats_spread_over_providers_before_models(tmp_path):
    r = _router(tmp_path, groq=Brain("groq"), openrouter=Brain("openrouter"))
    got = council.seats(r, 3)
    assert len(got) == 3 and len({s for s in got}) == 3
    assert {got[0][0], got[1][0]} == {"groq", "openrouter"}  # one per provider first


@pytest.mark.asyncio
async def test_two_round_debate_each_seat_answers_itself_and_sees_the_others(tmp_path):
    groq, other = Brain("groq"), Brain("openrouter")
    r = _router(tmp_path, groq=groq, openrouter=other)
    res = await council.debate(r, "SQLite or Postgres for Atlas memory?", style="redteam", rounds=2, n=3)
    assert res["ok"] and res["verdict"].startswith("## Recommendation")
    assert len(res["rounds"]) == 2 and all(len(rd) == 3 for rd in res["rounds"])
    # Each seat's text came from its own pinned brain, never a fallback.
    for a in res["rounds"][0]:
        provider, model = a["seat"].split("(", 1)[1].rstrip(")").split(": ", 1)
        assert a["text"] == f"{model} r1"
    # Round 2 shows every round-1 answer to every brain, and uses the red-team prompt.
    r2 = [m for b in (groq, other) for model, m in b.sent if "round 2" in m[0].content]
    assert len(r2) == 3 and all("r1" in m[1].content and "Earlier answers" in m[1].content for m in r2)
    first = [m for b in (groq, other) for model, m in b.sent if "round" not in m[0].content and "judge" not in m[0].content]
    assert all("adversarial" in m[0].content for m in first)
    assert res["notes"] == []


@pytest.mark.asyncio
async def test_a_failing_seat_is_left_empty_not_answered_by_another_brain(tmp_path):
    boom = ProviderError("groq: HTTP 429: rate limit", status=429, retryable=True, retry_after=40)
    groq = Brain("groq", fail={"openai/gpt-oss-120b": boom, "openai/gpt-oss-20b": boom})
    other = Brain("openrouter")
    r = _router(tmp_path, groq=groq, openrouter=other)
    res = await council.debate(r, "Q?", rounds=2, n=3)
    r1 = {a["seat"]: a for a in res["rounds"][0]}
    failed = [a for a in r1.values() if not a["text"]]
    assert len(failed) == 1 and failed[0]["error"] == "rate_minute"
    # The failed seat sits out round 2, the other two carry on.
    assert len(res["rounds"][1]) == 2 and res["ok"]
    assert "no answer" in council.history(res["rounds"])


@pytest.mark.asyncio
async def test_one_brain_only_is_refused_with_a_plain_reason(tmp_path):
    env = {"ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "ASSISTANT_DATA_DIR": str(tmp_path / "data"),
           "GROQ_API_KEY": "gsk_test_aaaaaaaaaaaaaaaaaaaaaaaa", "GROQ_FALLBACK_MODELS": "none"}
    r = ModelRouter(Settings.from_env(env))
    r._adapters["groq"] = Brain("groq")
    res = await council.debate(r, "Q?")
    assert res["ok"] is False and res["rounds"] == [] and "at least two different brains" in res["notes"][0]


@pytest.mark.asyncio
async def test_same_provider_seats_are_flagged_as_less_independent(tmp_path):
    env = {"ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "ASSISTANT_DATA_DIR": str(tmp_path / "data"),
           "GROQ_API_KEY": "gsk_test_aaaaaaaaaaaaaaaaaaaaaaaa", "GROQ_FALLBACK_MODELS": "openai/gpt-oss-120b,qwen/qwen3-32b"}
    r = ModelRouter(Settings.from_env(env))
    r._adapters["groq"] = Brain("groq")
    r._discovered["groq"] = None
    res = await council.debate(r, "Q?", rounds=1, n=3)
    assert res["ok"] and any("less independent" in n for n in res["notes"])


def test_history_cuts_long_answers_evenly():
    rounds = [[{"seat": "A", "text": "x" * 5000}, {"seat": "B", "text": "y" * 5000}]]
    h = council.history(rounds, limit=2000)
    assert h.count("[...cut to fit]") == 2 and len(h) < 2400


@pytest.mark.asyncio
async def test_tool_is_read_only_and_renders_verdict_first(tmp_path):
    r = _router(tmp_path, groq=Brain("groq"), openrouter=Brain("openrouter"))
    tool = council.build_council_tools(r)["council_debate"]
    assert tool.risk({}).value == "read" and tool.category == "thinking"
    out = await tool.run({"question": "Should Atlas use HawkinsDB?", "rounds": 1, "brains": 2})
    assert out.ok and out.output.startswith("## Recommendation") and "Brains: Brain A" in out.output


@pytest.mark.parametrize("text", ["red-team GPT's plan for the phone system", "give me a second opinion on this",
                                  "debate whether I should buy a GPU", "poke holes in my idea"])
def test_requests_that_offer_the_council(text):
    assert "thinking" in groups_for(text)


@pytest.mark.parametrize("text", ["play some Usher", "what's the weather", "call Mom"])
def test_everyday_requests_do_not(text):
    assert "thinking" not in groups_for(text)
