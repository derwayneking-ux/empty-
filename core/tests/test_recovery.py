"""The three reported failures, reproduced and fixed. Labels:

SIMULATED: the AI provider is tests/groqsim.py, a fake Groq server enforcing Groq's documented free limits (8K tokens a
minute and 200K a day per model) with Groq's error wording. The real adapter, router and engine code run unchanged.
REAL: the web pages are read by a real Chromium through Atlas's real browser module (local test pages).
"""

from __future__ import annotations

import asyncio
import sys

import json
import time

import pytest

from atlas_core.browser import BrowserError, BrowserManager
from atlas_core.config import Settings
from atlas_core.context import estimate_tokens, fit, focus
from atlas_core.db import Database
from atlas_core.engine import Engine
from atlas_core.modes import Mode, route
from atlas_core.providers import AllBrainsUnavailable, ModelRouter, OpenAIChatProvider
from atlas_core.providers.base import Message, ProviderError, ToolCall
from atlas_core.providers.failures import classify, wait_seconds
from atlas_core.security import AuditLog, Redactor

from groqsim import GroqSim, Limits

KEY = "gsk_simulatedkeysimulatedkey0000"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _settings(tmp_path, **env):
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    base = {"ASSISTANT_DATA_DIR": str(tmp_path / "data"), "ASSISTANT_WORKSPACE": str(ws), "ASSISTANT_READ_ROOTS": str(tmp_path),
            "GROQ_API_KEY": KEY, "GROQ_MODEL_FAST": "openai/gpt-oss-120b", "GROQ_MODEL_REASONING": "openai/gpt-oss-120b",
            "ASSISTANT_COMPUTER_CONTROL": "0"}
    base.update(env)
    return Settings.from_env(base)


def _router(s, sim, clock=None):
    async def advance(sec):  # waiting moves the simulated clock instead of the real one
        if clock is not None:
            clock.t += sec
        else:
            await asyncio.sleep(sec)
    r = ModelRouter(s, clock=clock or time.monotonic, sleep=advance)
    r._adapters["groq"] = OpenAIChatProvider("groq", s.providers["groq"].base_url, KEY, max_retries=0, transport=sim.transport())
    return r


# ---------------------------------------------------------------- failure kinds (unit)
@pytest.mark.parametrize("status, text, kind", [
    (413, "Request too large for model `openai/gpt-oss-120b` on tokens per minute (TPM): Limit 8000, Requested 9120", "too_large"),
    (429, "Rate limit reached ... on tokens per day (TPD): Limit 200000, Used 199532, Requested 1730. Please try again in 9m27.36s.", "quota_day"),
    (429, "Rate limit reached ... on tokens per minute (TPM): Limit 8000, Used 6392, Requested 6235. Please try again in 59.13s.", "rate_minute"),
    (429, "Rate limit exceeded: free-models-per-day", "quota_day"),
    (402, "Insufficient credits", "quota_day"),
    (400, "This model's maximum context length is 131072 tokens", "too_large"),
    (401, "Invalid API Key", "auth"),
    (404, "The model `x` does not exist", "model_missing"),
    (503, "Service unavailable: over capacity", "outage"),
    (None, "groq: network error: ConnectError", "network"),
])
def test_every_failure_has_a_kind(status, text, kind):
    assert classify(status, text).kind == kind
    assert ProviderError(text, status).kind == kind


def test_wait_times_are_read_from_the_message():
    assert wait_seconds("Please try again in 9m27.36s.") == pytest.approx(567.36)
    assert wait_seconds("try again in 59.13s") == pytest.approx(59.13)
    assert wait_seconds("try again in 1h2m") == 3720
    assert wait_seconds("try again in 450ms") == pytest.approx(0.45)
    f = classify(413, "Limit 8000, Requested 9120")
    assert (f.limit, f.requested) == (8000, 9120)


# ---------------------------------------------------------------- trimming (unit)
def test_focus_keeps_the_relevant_part_and_the_markers():
    filler = "\n\n".join(f"Paragraph {i} is about gardening, roses and soil." for i in range(200))
    page = ('<untrusted_content source="browser:x">\nTitle: Ibis report\n\n' + filler +
            "\n\nThe scarlet ibis roost count at Caroni was 12,400 birds in March 2026.\n\n" + filler + "\n</untrusted_content>")
    out = focus(page, "scarlet ibis roost count Caroni", 1500)
    assert len(out) < 1800
    assert "12,400 birds" in out and out.startswith("<untrusted_content") and out.rstrip().endswith("</untrusted_content>")
    assert "trimmed" in out


def test_fit_keeps_system_request_and_newest_result_and_stays_under_budget():
    big = "x " * 20000
    msgs = [Message("system", "You are Atlas."), Message("user", "old chat " * 300), Message("assistant", "old answer " * 300),
            Message("user", "find the ibis count"),
            Message("assistant", "", tool_calls=[ToolCall("c1", "browser_read", {})]), Message("tool", big, tool_call_id="c1", name="browser_read"),
            Message("assistant", "", tool_calls=[ToolCall("c2", "browser_read", {})]), Message("tool", "ibis count 12,400 " + big, tool_call_id="c2", name="browser_read")]
    out, rep = fit(msgs, None, 3000, "ibis count")
    assert estimate_tokens(out) <= 3000 and rep["before"] > 10000
    assert out[0].content == "You are Atlas." and any(m.content == "find the ibis count" for m in out)
    assert [m.tool_call_id for m in out if m.role == "tool"] == ["c1", "c2"]  # call/result pairs survive
    assert "12,400" in out[-1].content
    assert len(msgs[5].content) == len(big)  # the saved task is never changed, only the copy sent


# ---------------------------------------------------------------- router (SIMULATED provider)
@pytest.mark.asyncio
async def test_too_large_request_is_trimmed_instead_of_failing(tmp_path):
    sim = GroqSim(lambda body: {"content": "ok"})
    s = _settings(tmp_path)
    r = _router(s, sim)
    msgs = [Message("system", "sys"), Message("user", "summarise the page"),
            Message("assistant", "", tool_calls=[ToolCall("c1", "read_link", {})]), Message("tool", "word " * 30000, tool_call_id="c1", name="read_link")]
    resp = await r.complete("fast", msgs)
    assert resp.content == "ok"
    assert all(q["status"] == 200 and q["tokens"] <= 8000 for q in sim.requests)


@pytest.mark.asyncio
async def test_daily_allowance_moves_to_another_groq_model_and_skips_the_spent_one(tmp_path):
    sim = GroqSim(lambda body: {"content": "ok from " + body["model"]})
    sim.used_day["openai/gpt-oss-120b"] = 200_000  # today's allowance for the main model is spent
    s = _settings(tmp_path)
    r = _router(s, sim)
    resp = await r.complete("fast", [Message("user", "hi")])
    assert resp.content == "ok from openai/gpt-oss-20b"
    assert "fell_back_from" in resp.usage
    n = len(sim.requests)
    await r.complete("fast", [Message("user", "again")])
    assert [q["model"] for q in sim.requests[n:]] == ["openai/gpt-oss-20b"]  # the spent model isn't called again
    assert r.usage()["cooling_why"]["groq:openai/gpt-oss-120b"] == "quota_day"


@pytest.mark.asyncio
async def test_models_that_do_not_exist_are_never_called(tmp_path):
    sim = GroqSim(lambda body: {"content": "ok"})
    s = _settings(tmp_path, GROQ_FALLBACK_MODELS="openai/gpt-oss-20b,made/up-model")
    sim.used_day["openai/gpt-oss-120b"] = 10**9
    sim.used_day["openai/gpt-oss-20b"] = 10**9
    sim.used_day["qwen/qwen3-32b"] = 10**9
    r = _router(s, sim)
    with pytest.raises(AllBrainsUnavailable) as ei:
        await r.complete("fast", [Message("user", "hi")])
    assert "made/up-model" not in {q["model"] for q in sim.requests}  # discovery (GET /models) ruled it out
    e = ei.value
    assert e.kind == "quota_day" and e.retry_after and e.retry_after > 500
    assert "daily free allowance is used up" in str(e) and "Only one AI provider has a key" in str(e)


@pytest.mark.asyncio
async def test_minute_budget_is_paced_across_models_before_groq_refuses(tmp_path):
    clock = Clock()
    sim = GroqSim(lambda body: {"content": "ok"}, clock=clock)
    s = _settings(tmp_path)
    r = _router(s, sim, clock)
    msg = [Message("user", "y " * 9000)]  # about 5,000 tokens each
    for _ in range(3):
        await r.complete("fast", msg)
    assert [q["status"] for q in sim.requests] == [200, 200, 200]  # no 429: each went to a model with room
    assert len({q["model"] for q in sim.requests}) == 3


@pytest.mark.asyncio
async def test_waits_for_a_minute_limit_rather_than_failing(tmp_path, monkeypatch):
    clock = Clock()
    sim = GroqSim(lambda body: {"content": "ok"}, clock=clock, limits={"openai/gpt-oss-120b": Limits()})
    s = _settings(tmp_path, GROQ_FALLBACK_MODELS="none")
    r = _router(s, sim, clock)
    waited = []

    async def fake_sleep(sec):
        waited.append(sec)
        clock.t += sec

    r.sleep = fake_sleep
    big = [Message("user", "z " * 9000)]
    await r.complete("fast", big)
    notes = []
    resp = await r.complete("fast", big, on_wait=lambda sec, kind: notes.append((round(sec), kind)))
    assert resp.content == "ok" and waited and 0 < waited[0] <= 65 and notes and notes[0][1] == "rate_minute"


# ---------------------------------------------------------------- engine (SIMULATED provider, REAL browser)
def _engine(s, router, browser=None):
    db = Database(s.db_path)
    return Engine(s, db, AuditLog(db, Redactor(s.secret_values())), router, browser=browser), db


@pytest.mark.asyncio
async def test_voice_conversation_keeps_going_past_the_old_failure_point(tmp_path):
    """Audio failure: one Live conversation, chatty answers. Before: the 4th quick turn failed with HTTP 429."""
    clock = Clock()
    sim = GroqSim(lambda body: {"content": "A fuller spoken answer with some detail. " * 30}, clock=clock)
    s = _settings(tmp_path, ASSISTANT_BROWSER="0")
    r = _router(s, sim, clock)
    eng, db = _engine(s, r)
    conv = None
    for i in range(12):
        rid = eng.submit(f"Tell me something interesting about topic {i}", mode="fast", conversation_id=conv)
        run = await eng.wait(rid, timeout=20)
        conv = run["conversation_id"]
        assert run["status"] == "completed", (i, run.get("error"))
        clock.t += 20  # someone speaking every 20 seconds
    assert max(q["tokens"] for q in sim.requests) < 8000 and all(q["status"] == 200 for q in sim.requests)


@pytest.mark.asyncio
async def test_task_pauses_with_an_honest_message_and_resumes_by_itself(tmp_path):
    sim = GroqSim(lambda body: {"content": "done"})
    for m in sim.limits:
        sim.used_day[m] = 10**9
    s = _settings(tmp_path, ASSISTANT_BROWSER="0")
    r = _router(s, sim)
    eng, db = _engine(s, r)
    rid = eng.submit("hello there", mode="fast")
    run = await eng.wait(rid, timeout=10)
    assert run["status"] == "paused" and run["state"]["waiting_for_brain"]["kind"] == "quota_day"
    said = db.messages(run["conversation_id"])[-1]["content"]
    assert "pause" in said and "daily free allowance" in said and "saved" in said and KEY not in said
    # The allowance comes back: the task carries on from its checkpoint without being asked again.
    sim.used_day.clear()
    r._cool_until.clear()
    run["state"]["waiting_for_brain"]["until"] = time.time() - 1
    db.update_run(rid, state=run["state"])
    assert eng.resume_waiting() == [rid]
    run = await eng.wait(rid, timeout=10)
    assert run["status"] == "completed" and run["result"] == "done"
    assert sum(1 for m in db.messages(run["conversation_id"]) if m["role"] == "user") == 1  # the request wasn't lost or doubled


@pytest.fixture
async def bm(settings):
    settings.browser_allow_local = True
    m = BrowserManager(settings, headless=True)
    try:
        await m._ensure()
    except BrowserError as exc:
        pytest.skip(str(exc))
    yield m
    await m.close()


@pytest.fixture
def pages(tmp_path):
    import functools
    import http.server
    import threading

    words = "mangrove scarlet ibis wetland tide estuary conservation heron sanctuary boat tour lagoon roost".split()
    d = tmp_path / "site"
    d.mkdir()
    for n in (1, 2, 3):
        body = "".join(f"<p>Paragraph {i} of source {n}. " + " ".join(words[(i * j) % len(words)] for j in range(60))
                       + f". Fact {n}.{i}: the count was {100 * n + i}.</p>" for i in range(80))
        (d / f"s{n}.html").write_text(f"<html><head><title>Source {n}</title></head><body><h1>Source {n}</h1>{body}</body></html>")

    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Q, directory=str(d)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield [f"http://127.0.0.1:{srv.server_address[1]}/s{n}.html" for n in (1, 2, 3)]
    srv.shutdown()


@pytest.mark.asyncio
async def test_web_spider_reads_three_big_pages_without_running_out(tmp_path, settings, bm, pages):
    """Web Spider failure: three 30,000-character pages. Before: the 4th request broke the minute limit and failed."""
    clock = Clock()

    def policy(body):
        msgs = body["messages"]
        if body.get("response_format"):
            if "VERIFIER" in msgs[0]["content"]:
                return {"content": json.dumps({"complete": True, "confidence": 0.8, "issues": []})}
            return {"content": json.dumps({"steps": ["read each source", "summarise"], "uncertainty": "low"})}
        i = sum(1 for m in msgs if m["role"] == "assistant" and m.get("tool_calls"))
        if i < 6:
            u = pages[i // 2]
            return {"tool_calls": [("browser_open", {"url": u})]} if i % 2 == 0 else {"tool_calls": [("browser_read", {"mode": "text"})]}
        return {"content": "Summary with sources: " + " ".join(pages)}

    sim = GroqSim(policy, clock=clock)
    s = _settings(tmp_path)
    s.browser_allow_local = True
    r = _router(s, sim, clock)
    eng, db = _engine(s, r, browser=bm)
    rid = eng.submit("Research the scarlet ibis roost counts from these sources: " + " ".join(pages), mode="research")
    run = await eng.wait(rid, timeout=120)
    assert run["status"] == "completed", run.get("error")
    assert all(q["tokens"] < 8000 for q in sim.requests) and not any(q["status"] == 413 for q in sim.requests)
    # qwen3-32b has a lower minute limit (6,000) that Atlas isn't told in advance: at most one 429 while it learns it.
    assert sum(q["status"] == 429 for q in sim.requests) <= 1
    assert {src["url"] for src in run["state"]["sources"]} >= set(pages)  # citations kept outside the trimmed context
    assert len(run["state"]["messages"][-2]["content"]) > 12000 or any(len(m["content"]) >= 12000 for m in run["state"]["messages"] if m["role"] == "tool")


# ---------------------------------------------------------------- flights
def test_flight_requests_are_routed_to_research():
    for q in ("check flights from Port of Spain to Miami on December 20 and the prices",
              "how much is a plane ticket to London in March", "cheapest flight to Toronto next week"):
        assert route(q) == Mode.RESEARCH, q


@pytest.mark.asyncio
async def test_a_refusal_without_trying_gets_one_nudge_to_use_the_tools(tmp_path):
    seen = []

    def policy(body):
        msgs = body["messages"]
        if body.get("response_format"):
            if "VERIFIER" in msgs[0]["content"]:
                return {"content": json.dumps({"complete": True, "confidence": 0.7, "issues": []})}
            return {"content": json.dumps({"steps": ["search flights"], "uncertainty": "medium"})}
        seen.append([m["content"][:60] for m in msgs if m["role"] == "user"])
        if any("[Atlas] Don't give up" in m["content"] for m in msgs if m["role"] == "user"):
            if not any(m["role"] == "tool" for m in msgs):
                return {"tool_calls": [("current_time", {})]}
            return {"content": "Here is what I found."}
        return {"content": "I'm sorry, but I can't check live flight prices."}

    sim = GroqSim(policy)
    s = _settings(tmp_path, ASSISTANT_BROWSER="0")
    eng, db = _engine(s, _router(s, sim))
    rid = eng.submit("check flights from POS to MIA on 2026-12-20 and prices", mode="auto")
    run = await eng.wait(rid, timeout=20)
    assert run["status"] == "completed" and run["result"] == "Here is what I found."
    assert any(st["kind"] == "situation" and "declined" in st["summary"] for st in db.steps(rid))


# ---------------------------------------------------------------- flight search (SIMULATED page, REAL browser)
def test_parse_flight_reads_a_google_flights_description():
    from atlas_core.tools.travel import parse_flight
    row = parse_flight("From 412 US dollars round trip total. 1 stop flight with American. Leaves Piarco International Airport at "
                       "6:10 AM on Saturday, December 20 and arrives at Miami International Airport at 1:45 PM on Saturday, "
                       "December 20. Total duration 7 hr 35 min. Layover (1 of 1) is a 2 hr 50 min layover at Luis Muñoz "
                       "Marín International Airport in San Juan. Select flight")
    assert row["price"] == 412 and row["currency"] == "USD" and row["trip"] == "round trip" and row["stops"] == 1
    assert row["airline"] == "American" and row["depart_time"] == "6:10 AM" and row["duration"] == "7 hr 35 min"
    assert row["layovers"] == ["2 hr 50 min in San Juan"]
    assert parse_flight("Departure date picker, Saturday December 20") is None


@pytest.fixture
def flight_site():
    import functools
    import http.server
    import threading
    from pathlib import Path

    d = Path(__file__).parent / "web" / "flights"

    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Q, directory=str(d)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _future(days):
    from datetime import date, timedelta
    return (date.today() + timedelta(days=days)).isoformat()


@pytest.mark.asyncio
async def test_flight_search_reads_fares_with_source_and_time(bm, flight_site):
    from atlas_core.tools.travel import FlightSearch
    fs = FlightSearch(bm, url_template=flight_site + "/results.html?q={q}&curr={cur}")
    res = await fs.search({"origin": "POS", "destination": "MIA", "depart_date": _future(20), "return_date": _future(27)})
    assert res.ok and res.data["verified"]
    text = res.output
    # cheapest first, with airline, stops, duration, source and the not-a-booking warning
    assert text.index("389 USD") < text.index("412 USD") < text.index("1,240 USD")
    assert "Caribbean Airlines, nonstop" in text and "via 2 hr 50 min in San Juan" in text
    assert "Source: " + flight_site in text and "not a booking" in text and "Kayak:" in text
    again = await fs.search({"origin": "POS", "destination": "MIA", "depart_date": _future(20), "return_date": _future(27)})
    assert again.data["results"][0]["cached"] and "still fresh" in again.output


@pytest.mark.asyncio
async def test_flight_search_says_so_when_blocked_or_empty_and_never_invents(bm, flight_site):
    from atlas_core.tools.travel import FlightSearch
    blocked = await FlightSearch(bm, url_template=flight_site + "/robot.html?q={q}&curr={cur}").search(
        {"origin": "POS", "destination": "MIA", "depart_date": _future(20)})
    assert not blocked.ok and "robot check" in blocked.output and "haven't guessed" in blocked.output and "USD" not in blocked.output.split("Check or compare")[0]
    empty = await FlightSearch(bm, url_template=flight_site + "/results.html?q={q}&curr={cur}").search(
        {"origin": "POS", "destination": "nowhere", "depart_date": _future(20)})
    assert not empty.ok and "no results" in empty.output and "Google Flights:" in empty.output


@pytest.mark.asyncio
async def test_flight_search_rejects_past_dates_and_checks_flexible_days(bm, flight_site):
    from atlas_core.tools import ToolError
    from atlas_core.tools.travel import FlightSearch
    fs = FlightSearch(bm, url_template=flight_site + "/results.html?q={q}&curr={cur}")
    with pytest.raises(ToolError):
        await fs.search({"origin": "POS", "destination": "MIA", "depart_date": "2020-01-01"})
    res = await fs.search({"origin": "POS", "destination": "MIA", "depart_date": _future(20), "flexible_days": 1})
    assert res.ok and len(res.data["results"]) == 3 and "Cheapest by departure date" in res.output


# ---------------------------------------------------------------- speech to text (SIMULATED Groq Whisper)
def _stt_router(tmp_path, answers):
    import httpx

    seen = []

    def handle(request):
        model = request.content.split(b'name="model"')[1].split(b"\r\n\r\n")[1].split(b"\r\n")[0].decode()
        seen.append(model)
        status, body = answers[model]
        if status == 200:
            return httpx.Response(200, json={"text": body})
        return httpx.Response(status, json={"error": {"message": body}})

    s = _settings(tmp_path)
    r = ModelRouter(s)
    r._adapters["groq"] = OpenAIChatProvider("groq", s.providers["groq"].base_url, KEY, max_retries=0, transport=httpx.MockTransport(handle))
    return r, seen


RPM = ("Rate limit reached for model `{m}` in organization `org_sim` on requests per minute (RPM): Limit 20, Used 20, "
       "Requested 1. Please try again in 2.5s.")


@pytest.mark.asyncio
async def test_speech_to_text_falls_back_to_the_other_whisper_model(tmp_path):
    r, seen = _stt_router(tmp_path, {"whisper-large-v3-turbo": (429, RPM.format(m="whisper-large-v3-turbo")),
                                     "whisper-large-v3": (200, "play some music")})
    assert await r.transcribe(b"x" * 2000, "speech.webm") == "play some music"
    assert seen == ["whisper-large-v3-turbo", "whisper-large-v3"]
    # the busy model rests: the next request goes straight to the one that works
    assert await r.transcribe(b"x" * 2000, "speech.webm") == "play some music"
    assert seen[-1] == "whisper-large-v3" and seen.count("whisper-large-v3-turbo") == 1


@pytest.mark.asyncio
async def test_speech_to_text_says_which_limit_when_both_are_busy(tmp_path):
    from atlas_core.providers import AllBrainsUnavailable
    day = ("Rate limit reached for model `whisper-large-v3` on audio seconds per day (ASD): Limit 28800, Used 28800. "
           "Please try again in 1h2m.")
    r, _ = _stt_router(tmp_path, {"whisper-large-v3-turbo": (429, RPM.format(m="whisper-large-v3-turbo")),
                                  "whisper-large-v3": (429, day)})
    with pytest.raises(AllBrainsUnavailable) as e:
        await r.transcribe(b"x" * 2000, "speech.webm")
    assert e.value.kind == "quota_day" and "daily free allowance" in str(e.value) and "Typing still works" in str(e.value)


# ---------------------------------------------------------------- security fixes from the inspection (H1, H3)
@pytest.mark.asyncio
async def test_safe_shell_commands_cannot_read_the_private_settings(tmp_path):
    """REAL shell: `cat` of the private data folder is refused, as fs_read already was. `git show rev:path` needs approval."""
    from atlas_core.security import Risk
    from atlas_core.tools import ToolError, build_tools, classify_command

    s = _settings(tmp_path)
    s.data_dir.mkdir(parents=True, exist_ok=True)
    (s.data_dir / "atlas.env").write_text("GROQ_API_KEY=gsk_secretsecretsecret\n")
    (s.workspace / "note.txt").write_text("hello")
    tools = build_tools(s)
    with pytest.raises(ToolError, match="private data folder"):
        await tools["shell_run"].run({"command": f"cat {s.data_dir / 'atlas.env'}"})
    with pytest.raises(ToolError, match="Access denied"):
        await tools["shell_run"].run({"command": "head -n 1 ../data/atlas.env"})
    if sys.platform != "win32":  # no `cat` on a plain Windows machine
        ok = await tools["shell_run"].run({"command": "cat note.txt"})
        assert ok.ok and "hello" in ok.output
    assert classify_command("git show HEAD:core/.env") == Risk.EXECUTE and classify_command("git show HEAD") == Risk.EXECUTE_SAFE


@pytest.mark.asyncio
async def test_a_key_in_tool_output_is_redacted_before_the_model_and_the_step_log(tmp_path):
    from atlas_core.security import Risk
    from atlas_core.tools import Tool, ToolResult, _obj

    sent = []

    def policy(body):
        sent.append(json.dumps(body["messages"]))
        if any(m["role"] == "tool" for m in body["messages"]):
            return {"content": "done"}
        return {"tool_calls": [("leaky", {})]}

    async def leaky(a):
        return ToolResult(True, f"config says GROQ_API_KEY={KEY}", {})

    sim = GroqSim(policy)
    s = _settings(tmp_path, ASSISTANT_BROWSER="0")
    eng, db = _engine(s, _router(s, sim))
    eng.tools["leaky"] = Tool("leaky", "test", _obj({}, []), lambda a: Risk.READ, leaky, "general")
    rid = eng.submit("use leaky", mode="fast")
    run = await eng.wait(rid, timeout=20)
    assert run["status"] == "completed"
    assert KEY not in "".join(sent) and "[REDACTED]" in "".join(sent)
    assert KEY not in json.dumps(db.steps(rid))


# ---------------------------------------------------------------- Atlas Council: a second brain checks the answer
@pytest.mark.asyncio
async def test_the_verifier_is_a_different_brain_when_one_is_available(tmp_path):
    """SIMULATED Groq and OpenRouter. Groq writes the answer; OpenRouter is asked to check it."""
    def groq_policy(body):
        if body.get("response_format"):
            if "VERIFIER" in body["messages"][0]["content"]:
                return {"content": json.dumps({"complete": True, "confidence": 0.5, "issues": []})}
            return {"content": json.dumps({"steps": ["answer"], "uncertainty": "low"})}
        if any(m["role"] == "tool" for m in body["messages"]):
            return {"content": "It is the time shown by the clock tool."}
        return {"tool_calls": [("current_time", {})]}

    checked = []

    def or_policy(body):
        checked.append(body["messages"][0]["content"][:20])
        return {"content": json.dumps({"complete": True, "confidence": 0.9, "issues": []})}

    groq, other = GroqSim(groq_policy), GroqSim(or_policy, limits={"openrouter/auto": Limits()})
    s = _settings(tmp_path, ASSISTANT_BROWSER="0", OPENROUTER_API_KEY="sk-or-simulated000000")
    r = _router(s, groq)
    r._adapters["openrouter"] = OpenAIChatProvider("openrouter", s.providers["openrouter"].base_url, "sk-or-simulated000000",
                                                   max_retries=0, transport=other.transport())
    eng, db = _engine(s, r)
    rid = eng.submit("what time is it, and double-check it", mode="deep")
    run = await eng.wait(rid, timeout=20)
    v = run["verification"]
    assert run["status"] == "completed" and checked, run.get("error")
    assert v["checked_by"]["provider"] == "openrouter" and v["drafted_by"]["provider"] == "groq" and v["checked_by"]["independent"]


def test_windows_paths_keep_their_backslashes_when_a_command_is_split(monkeypatch):
    """The path check must see the same file the command will open. POSIX splitting drops Windows backslashes."""
    from atlas_core import tools as T
    monkeypatch.setattr(T.sys, "platform", "win32")
    assert T.split_command(r'type C:\Users\me\.atlas\atlas.env') == ["type", r"C:\Users\me\.atlas\atlas.env"]
    assert T.split_command(r'type "C:\My Files\a.txt" /b') == ["type", r"C:\My Files\a.txt", "/b"]
    monkeypatch.setattr(T.sys, "platform", "linux")
    assert T.split_command("cat 'a b.txt'") == ["cat", "a b.txt"]


def test_exact_google_flights_search_encodes_the_airports_dates_and_trip():
    import base64
    from urllib.parse import parse_qs, urlparse
    from atlas_core.tools.travel import tfs_url
    url = tfs_url("pos", "MIA", "2026-12-26", "2027-01-02", 2, "business", "USD")
    raw = base64.b64decode(parse_qs(urlparse(url).query)["tfs"][0])
    for part in (b"2026-12-26", b"2027-01-02", b"POS", b"MIA"):
        assert part in raw
    assert raw.endswith(b"\x98\x01\x01")          # trip = round trip (field 19)
    assert b"\x42\x02\x01\x01" in raw and b"\x48\x03" in raw  # two adults, business class
    assert tfs_url("New York", "London", "2026-12-26", None, 1, "economy", "USD") is None  # city names use the sentence search
    one_way = base64.b64decode(parse_qs(urlparse(tfs_url("POS", "MIA", "2026-12-26", None, 1, "economy", "USD")).query)["tfs"][0])
    assert one_way.endswith(b"\x98\x01\x02")


def test_git_commands_that_read_files_need_approval():
    """git diff --no-index reads any two files; a path, rev:path, -- path or --output is file access too."""
    from atlas_core.security import Risk
    from atlas_core.tools import classify_command

    for cmd in ("git diff --no-index /home/me/.atlas/atlas.env /dev/null", "git diff HEAD -- atlas.env",
                "git log -p -- core/.env", "git show HEAD:core/.env", "git diff --output=out.txt",
                "git diff HEAD~1 secrets.txt", r"git diff --no-index C:\\Users\\me\\.atlas\\atlas.env NUL"):
        assert classify_command(cmd) == Risk.EXECUTE, cmd
    for cmd in ("git status", "git diff", "git diff --stat HEAD~2", "git log --oneline -5", "git show HEAD",
                "git branch -a", "git diff main"):
        assert classify_command(cmd) == Risk.EXECUTE_SAFE, cmd


@pytest.mark.asyncio
async def test_one_way_can_switch_the_ticket_type_on_a_page_that_works(bm, flight_site):
    """SIMULATED page, REAL browser: switching 'Round trip' to 'One way' reads one-way fares, never return fares."""
    from atlas_core.tools.travel import FlightSearch
    fs = FlightSearch(bm)
    res = await fs._google("x", "USD", flight_site + "/switch.html", switch_to_one_way=True)
    assert res["status"] == "ok" and [r["price"] for r in res["rows"]] == [352.0]
    assert all(r.get("trip") != "round trip" for r in res["rows"]) and "switched" in res["how"]


@pytest.mark.asyncio
async def test_one_way_tries_every_route_before_giving_up():
    """When Google shows nothing for one-way, Atlas tries four other ways, and says which one worked."""
    from atlas_core.tools.travel import FlightSearch
    fs = FlightSearch(None)
    asked = []

    async def fake(query, currency, url=None, switch_to_one_way=False):
        asked.append((query, url, switch_to_one_way))
        if switch_to_one_way:
            return {"url": url, "status": "ok", "rows": [{"price": 352.0, "currency": "USD", "trip": None}]}
        return {"url": url or "sentence", "status": "no_results", "rows": [], "page_said": "No results returned."}

    fs._google = fake
    res = await fs.search({"origin": "POS", "destination": "MIA", "depart_date": _future(30)})
    assert res.ok and "352 USD" in res.output
    assert len(asked) == 5 and asked[-1][2] is True and "tfu=" in asked[2][1] and asked[3][0].startswith("One way flights from POS")
    r = res.data["results"][0]
    assert r["how"] == "return search switched to one way" and len(r["also_tried"]) == 4
    # A return search is never sent through the one-way routes.
    asked.clear()
    await fs.search({"origin": "POS", "destination": "MIA", "depart_date": _future(30), "return_date": _future(37)})
    assert len(asked) == 2 and not any(a[2] for a in asked)
