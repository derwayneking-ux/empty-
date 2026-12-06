"""Routing between brains, carrying context across brains, the Council and the self-check."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from atlas import brains, llm
from atlas.config import Settings
from atlas.server import create_app

H = {"x-atlas-client": "1"}


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "OLLAMA_ENABLED"):
        monkeypatch.delenv(k, raising=False)


def settings(**keys):
    return Settings(keys=keys)


def test_routing_picks_fast_or_strong():
    s = settings(groq="g", anthropic="a")
    assert brains.route(s, "what time is it in Tokyo?") == "groq"
    assert brains.route(s, "Analyze these two contracts and compare the risks") == "anthropic"
    assert brains.route(s, "x" * 500) == "anthropic"
    s.provider = "groq"
    assert brains.route(s, "Analyze this") == "groq"  # a chosen brain is always used
    assert brains.route(settings(), "hi") is None
    assert brains.route(settings(ollama="local"), "hi") == "ollama"


def answers(by_provider, seen=None):
    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        if seen is not None:
            seen.append((provider, system, [dict(m) for m in history]))
        v = by_provider[provider]
        if isinstance(v, Exception):
            raise v
        text = v(system, history) if callable(v) else v
        return llm.Reply(text, [], {"role": "assistant", "content": text})
    return complete


def test_council_compares_members_and_judges(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "complete", answers({
        "anthropic": lambda sys, h: ("Final: 42. Council: two agreed, one said 41 and was wrong."
                                     if "lead a council" in sys else "42"),
        "groq": "41", "openai": llm.LLMError("rate limited")}, seen))
    r = asyncio.run(brains.council(settings(anthropic="a", groq="g", openai="o"), "sys", "6*7?"))
    assert r["judge"] == "anthropic" and r["answer"].startswith("Final: 42")
    assert {m["provider"]: m["ok"] for m in r["members"]} == {"anthropic": True, "openai": False, "groq": True}
    judge_call = [h for p, sys, h in seen if "lead a council" in sys][0]
    assert "Member 1" in judge_call[0]["content"] and "41" in judge_call[0]["content"]


def test_council_needs_two_brains():
    with pytest.raises(llm.LLMError, match="at least two"):
        asyncio.run(brains.council(settings(groq="g"), "sys", "q"))


def test_self_check(monkeypatch):
    monkeypatch.setattr(llm, "complete", answers({"groq": "OK"}))
    assert asyncio.run(brains.self_check(settings(groq="g"), "groq", "2+2?", "4")) == ("4", False)
    monkeypatch.setattr(llm, "complete", answers({"groq": "2 + 2 = 4"}))
    assert asyncio.run(brains.self_check(settings(groq="g"), "groq", "2+2?", "5")) == ("2 + 2 = 4", True)


def test_context_follows_you_to_another_brain(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "complete", answers({"groq": "Hi Sam.", "anthropic": "Your name is Sam."}, seen))
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/keys", headers=H, json={"provider": "groq", "key": "g" * 20})
        c.post("/api/keys", headers=H, json={"provider": "anthropic", "key": "sk-ant-" + "a" * 20})
        c.post("/api/settings", headers=H, json={"provider": ""})
        r1 = c.post("/api/chat", headers=H, json={"text": "hi, I'm Sam"}).json()
        r2 = c.post("/api/chat", headers=H, json={"text": "Analyze what my name is and explain why"}).json()
    assert r1["brain"]["provider"] == "groq" and r2["brain"]["provider"] == "anthropic"
    history = seen[-1][2]
    assert [m["content"] for m in history] == ["hi, I'm Sam", "Hi Sam.", "Analyze what my name is and explain why"]


def test_council_and_self_check_through_chat(monkeypatch):
    monkeypatch.setattr(llm, "complete", answers({
        "groq": lambda sys, h: "OK" if "careful reviewer" in sys else "Paris",
        "anthropic": lambda sys, h: "Paris. Council: both agreed." if "lead a council" in sys else "Paris"}))
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/keys", headers=H, json={"provider": "groq", "key": "g" * 20})
        c.post("/api/keys", headers=H, json={"provider": "anthropic", "key": "sk-ant-" + "a" * 20})
        c.post("/api/settings", headers=H, json={"provider": "groq", "verify_answers": True})
        r = c.post("/api/chat", headers=H, json={"text": "capital of France?"}).json()
        assert r["answer"] == "Paris" and r["brain"]["checked"] == "ok"
        r = c.post("/api/chat", headers=H, json={"text": "capital of France?", "council": True}).json()
        assert "Council: both agreed" in r["answer"] and len(r["brain"]["council"]) == 2
        assert c.get("/api/chat").json()["messages"][-1]["brain"]["judge"] == "Claude (Anthropic)"


def test_local_ai_not_running_is_explained(monkeypatch):
    import httpx

    real = httpx.AsyncClient

    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda *a, **kw: real(*a, **{**kw, "transport": httpx.MockTransport(refuse)}))
    with pytest.raises(llm.LLMError, match="Ollama"):
        asyncio.run(llm.complete("ollama", "local", "llama3.2", "s", [llm.user_message("hi")], []))


def test_atlas_says_plainly_what_did_not_happen():
    from atlas.agent import atlas_note

    assert atlas_note([{"tool": "calculate", "ok": True, "denied": False, "why": "4"}]) == ""
    note = atlas_note([{"tool": "files_write", "ok": False, "denied": True, "why": "The user did not allow this."},
                       {"tool": "web_read", "ok": False, "denied": False, "why": "That page could not be reached."}])
    assert note == ("\n\n— Atlas: files_write was not run because you did not allow it; web_read did not work "
                    "(That page could not be reached.).")
    # a failure the AI then fixed with the same tool is not reported
    assert atlas_note([{"tool": "files_read", "ok": False, "denied": False, "why": "no such file"},
                       {"tool": "files_read", "ok": True, "denied": False, "why": "hello"}]) == ""


def test_every_tool_that_asks_has_a_plain_explanation():
    from atlas.agent import explain
    from atlas.security import needs_approval
    from atlas.server import create_app

    tools = create_app().state.assistant.tools
    generic = [n for n, t in tools.items()
               if any(needs_approval(t.risk(a)) for a in ({}, {"target": "https://x.org"}, {"server": "s"}))
               and explain(n, {}).startswith("Run ")]
    assert generic == []


def test_atlas_adds_the_calculators_exact_result_when_the_answer_misquotes_it():
    from atlas.agent import exact_results

    calc = [{"tool": "calculate", "ok": True, "denied": False, "why": "48271 * 913 = 44071423"}]
    assert exact_results("The result is 44,071,423.", calc) == ""
    assert exact_results("The result is 44 071 423.", calc) == ""
    assert exact_results("The result of 48271 * 913 is 44,070,723.", calc) == \
        "\n\n— Atlas: the calculator's exact result is 44071423."
    assert exact_results("It is about 44 million.", [{"tool": "calculate", "ok": False, "denied": False, "why": "bad"}]) == ""


def test_the_approval_card_says_how_much_will_be_saved():
    from atlas.agent import explain

    assert explain("files_write", {"path": "a.txt", "content": "hello"}) == 'Save the file "a.txt" in Atlas\'s folder (5 characters).'
    assert explain("files_write", {"path": "f.txt", "lines": ["apple", "pear"]}) == 'Save the file "f.txt" in Atlas\'s folder (2 lines).'


def test_a_backup_brain_answers_when_one_does_not(tmp_path, monkeypatch):
    import asyncio
    import json

    from fastapi.testclient import TestClient

    from atlas import llm
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("OLLAMA_ENABLED", "1")
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    calls = []
    plan = {"groq": "busy"}

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        calls.append(provider)
        if provider == "groq" and plan["groq"] == "busy":
            raise llm.LLMError("Groq answered with an error (429): rate limit reached")
        if provider == "groq" and plan["groq"] == "tool then fail":
            if history[-1].get("role") == "tool" or isinstance(history[-1].get("content"), list):
                raise llm.LLMError("Groq answered with an error (500)")
            args = {"expression": "2+2"}
            return llm.Reply("", [llm.ToolCall("c1", "calculate", args)], {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "calculate", "arguments": json.dumps(args)}}]})
        return llm.Reply(f"Answer from {provider}.", [], {"role": "assistant", "content": f"Answer from {provider}."})

    monkeypatch.setattr(llm, "complete", complete)
    h = {"x-atlas-client": "1"}
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        r = c.post("/api/chat", json={"text": "hello"}, headers=h).json()
        assert calls == ["groq", "ollama"] and r["answer"].startswith("Answer from ollama.")
        assert "Groq" in r["answer"] and "did not answer (busy or over its limit)" in r["answer"]
        assert r["brain"]["provider"] == "ollama" and r["brain"]["backup_for"] == ["groq"]
        # a brain that already ran a tool is not replaced: the tool would run twice
        calls.clear()
        plan["groq"] = "tool then fail"
        r = c.post("/api/chat", json={"text": "what is 2+2"}, headers=h)
        assert r.status_code == 502 and calls == ["groq", "groq"]
        # all well: no note
        plan["groq"] = "fine"
        r = c.post("/api/chat", json={"text": "hi"}, headers=h).json()
        assert r["answer"] == "Answer from groq." and "backup_for" not in r["brain"]

    # planning and reports: the strongest brain that answers
    app = create_app()
    plan["groq"] = "busy"
    calls.clear()
    assert asyncio.run(app.state.assistant.ask_ai("sys", "plan this")) == "Answer from ollama."
    assert calls == ["groq", "ollama"]


def test_reasons_are_said_plainly():
    from atlas.brains import short_reason

    assert short_reason("Groq answered with an error (429): rate limit") == "busy or over its limit"
    assert short_reason("Invalid API key (401)") == "its key was refused"
    assert short_reason("The local AI did not answer (ReadTimeout).") == "it took too long"
    assert short_reason("The local AI (Ollama) is not running.") == "it could not be reached"
    assert short_reason("weird") == "an error"


def test_tools_that_ask_nothing_run_at_the_same_time(tmp_path, monkeypatch):
    import asyncio
    import time as _t

    from atlas import llm
    from atlas.security import Risk
    from atlas.server import create_app
    from atlas.tools import Tool, ToolResult

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    a = create_app().state.assistant
    order = []

    def slow(name, risk):
        async def run(args):
            order.append(f"{name} start")
            await asyncio.sleep(0.3)
            order.append(f"{name} end")
            return ToolResult(True, name)
        return Tool(name, "slow", {"type": "object"}, lambda args: risk, run)

    a.tools.update({"read_a": slow("read_a", Risk.READ), "read_b": slow("read_b", Risk.READ),
                    "write_c": slow("write_c", Risk.READ)})
    calls = [llm.ToolCall("1", "read_a", {}), llm.ToolCall("2", "read_b", {})]
    t0 = _t.monotonic()
    assert asyncio.run(a.run_tools(calls)) == [("read_a", False), ("read_b", False)]  # results stay in order
    assert _t.monotonic() - t0 < 0.5 and order[:2] == ["read_a start", "read_b start"]
    # one that asks: all one by one, as asked (simulation mode answers the question, so nothing waits)
    a.tools["write_c"] = slow("write_c", Risk.WRITE)
    monkeypatch.setattr(a, "settings", lambda: __import__("atlas.config", fromlist=["Settings"]).Settings(simulate=True))
    order.clear()
    asyncio.run(a.run_tools([llm.ToolCall("1", "read_a", {}), llm.ToolCall("3", "write_c", {})]))
    assert order == ["read_a start", "read_a end"]  # the write was simulated, after the read finished


def test_answers_from_the_web_carry_their_real_links(tmp_path, monkeypatch):
    import json

    from fastapi.testclient import TestClient

    from atlas import builtin, llm
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)

    async def search(q, client=None):
        return [{"title": "Boiling point", "url": "https://en.wikipedia.org/wiki/Boiling_point", "snippet": "100 °C",
                 "source": "Wikipedia"}]

    monkeypatch.setattr(builtin, "search", search)
    replies = [llm.Reply("", [llm.ToolCall("c1", "web_search", {"query": "boiling"})], {"role": "assistant", "content": "",
               "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "web_search",
                                                                            "arguments": json.dumps({"query": "boiling"})}}]}),
               llm.Reply("It is 100 °C (Wikipedia).", [], {"role": "assistant", "content": "It is 100 °C (Wikipedia)."})]

    async def complete(*a, **k):
        return replies.pop(0)

    monkeypatch.setattr(llm, "complete", complete)
    h = {"x-atlas-client": "1"}
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/settings", json={"simulate": False}, headers=h)
        import threading
        out = {}
        t = threading.Thread(target=lambda: out.setdefault("r", c.post("/api/chat", json={"text": "boiling point?"}, headers=h)))
        t.start()
        import time as _t
        for _ in range(100):
            ap = c.get("/api/approvals", headers=h).json()
            if ap:
                c.post(f"/api/approvals/{ap[0]['id']}", json={"allow": True}, headers=h)
                break
            _t.sleep(0.02)
        t.join(10)
        answer = out["r"].json()["answer"]
    # the model named its source but gave no link: Atlas adds the one the search really returned
    assert answer.endswith("— Atlas: sources: https://en.wikipedia.org/wiki/Boiling_point")


def test_wrapped_or_misnamed_arguments_are_repaired():
    from atlas.tools import _obj, repair_args

    s = {"type": "string"}
    contact = _obj({"name": s, "phone": s, "email": s, "note": s}, ["name"])
    assert repair_args(contact, {"contact": {"name": "Sam Rivera", "phone": "+1 555 0100"}}) == \
        {"name": "Sam Rivera", "phone": "+1 555 0100"}
    assert repair_args(contact, {"parameters": {"first_name": "Sam", "last_name": "Rivera"}})["name"] == "Sam Rivera"
    assert repair_args(contact, {"name": "Sam", "email": "null", "note": "None"}) == {"name": "Sam"}
    assert repair_args(contact, {"name": "Sam", "contact": {"name": "Not this"}}) == {"name": "Sam"}  # right names win
    event = _obj({"title": s, "when": s, "minutes": {"type": "number"}}, ["title", "when"])
    assert repair_args(event, {"event": {"title": "Lunch", "when": "tomorrow 1pm"}, "minutes": 60}) == \
        {"minutes": 60, "title": "Lunch", "when": "tomorrow 1pm"}
    mcp = _obj({"server": s, "tool": s, "arguments": {"type": "object"}}, ["server", "tool"])
    assert repair_args(mcp, {"server": "x", "tool": "y", "arguments": {"a": 1}})["arguments"] == {"a": 1}  # kept as is
    assert repair_args(contact, "not a dict") == {}
    call = _obj({"number": s, "contact": s}, [])
    names = frozenset({"contact_find", "call_start"})
    assert repair_args(call, {"contact": "contact_find", "query": "Sam Rivera"}, names) == {"contact": "Sam Rivera", "query": "Sam Rivera"}
    assert repair_args(call, {"contact": "contact_find"}, names) == {}  # nothing better: the nonsense is dropped


def test_trying_a_brain_before_switching(tmp_path, monkeypatch):
    import asyncio
    import json

    from fastapi.testclient import TestClient

    from atlas import llm
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    monkeypatch.setenv("OLLAMA_ENABLED", "1")
    behaviour = {"groq": "good", "ollama": "sloppy"}

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        q = history[0]["content"]
        good = behaviour[provider] == "good"
        if "capital of France" in q:
            return llm.Reply("Paris." if good else "Lyon", [], {})
        if "READY" in q:
            return llm.Reply("READY" if good else "Sure! READY", [], {})
        if history[-1].get("role") == "tool":
            assert history[-1]["content"] == "44071423"
            return llm.Reply("48271 * 913 = 44,071,423.", [], {})
        if good:
            args = {"expression": "48271 * 913"}
            return llm.Reply("", [llm.ToolCall("c1", "calculate", args)], {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "calculate", "arguments": json.dumps(args)}}]})
        return llm.Reply("It is about 44 million.", [], {})

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        h = {"x-atlas-client": "1"}
        r = c.post("/api/brains/test", headers=h, json={"provider": "groq"}).json()
        assert (r["passed"], r["total"], r["verdict"]) == (3, 3, "Ready to use.")
        assert [x["name"] for x in r["checks"]] == ["a plain answer", "using a tool", "following an exact instruction"]
        r = c.post("/api/brains/test", headers=h, json={"provider": "ollama", "model": "tiny:1b"}).json()
        assert r["passed"] == 0 and r["model"] == "tiny:1b" and r["verdict"] == "Not ready for Atlas's work."
        assert r["checks"][1]["detail"].startswith("did not use the tool")
        assert c.post("/api/brains/test", headers=h, json={"provider": "openai"}).status_code == 400  # no key
        assert c.get("/api/settings").json()["provider"] == ""  # testing does not switch


def test_next_step_guesses_follow_what_worked():
    from atlas.agent import next_steps

    assert next_steps([{"tool": "research_report", "ok": True}, {"tool": "calendar_add", "ok": True}]) == [
        "Make slides from this report", "Give me the five most important points", "Remind me 30 minutes before it"]
    assert next_steps([{"tool": "calendar_add", "ok": False}]) == []  # nothing to follow up on what failed
    assert next_steps([{"tool": "calculate", "ok": True}]) == []
