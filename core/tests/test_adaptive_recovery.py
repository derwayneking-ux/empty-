"""Adaptive recovery (recovery.py) through the real engine with a scripted brain.

Each test makes a task fail the way tasks really get stuck, and checks Atlas changes course or stops honestly:
the model is told (once), a tool that keeps failing is refused for the rest of the task, and a task that only
fails ends with a blocker report instead of spending the whole step limit. A healthy task is never interrupted.
"""

from __future__ import annotations

import json

import pytest

from atlas_core import recovery
from atlas_core.engine import Engine
from atlas_core.providers.scripted import reply
from atlas_core.security import Risk
from atlas_core.tools import Tool, ToolError, ToolResult

OK = reply(json.dumps({"complete": True, "confidence": 0.9, "issues": []}))
SCHEMA = {"type": "object", "properties": {"q": {"type": "string"}}}


def _tool(name, fn, risk=Risk.READ):
    async def run(a):
        return fn(a)
    return Tool(name, name, SCHEMA, lambda a: risk, run)


def _fail(a):
    raise ToolError(f"selector #{a.get('q')} not found on the page")


def _engine(settings, make_engine, tools):
    proto = make_engine()
    return Engine(settings, proto.db, proto.audit, proto.router, tools=tools)


def _recovery_kinds(eng, rid):
    return [s["payload"]["kind"] for s in eng.db.steps(rid) if s["kind"] == "recovery"]


def _notes(scripted):
    return [m["content"] for c in scripted.calls for m in c["messages"] if m["role"] == "user" and "Atlas recovery" in m["content"]]


async def test_a_tool_that_keeps_failing_is_set_aside_and_the_task_switches(make_engine, scripted, settings):
    used = []
    tools = {"click_it": _tool("click_it", _fail),
             "other_way": _tool("other_way", lambda a: used.append(1) or ToolResult(True, "done the other way"))}
    eng = _engine(settings, make_engine, tools)
    scripted.push(*(reply("", [("click_it", {"q": f"btn{i}"})]) for i in range(3)),
                  reply("", [("click_it", {"q": "btn9"})]),  # after the note: refused without running
                  reply("", [("other_way", {})]), reply("Done another way."), OK)
    run = await eng.wait(eng.submit("press the button", mode="fast"))
    assert run["status"] == "completed" and used == [1]
    kinds = _recovery_kinds(eng, run["id"])
    assert kinds[0] == "tool_struggling" and "give_up" not in kinds  # ignoring the advice also counts toward a streak
    assert run["state"]["avoid"] == ["click_it"]
    blocked = [m for m in run["state"]["messages"] if m["role"] == "tool" and m["name"] == "click_it"][-1]
    assert blocked["content"].startswith("BLOCKED") and "set aside" in blocked["content"]
    assert len(_notes(scripted)) >= 1


async def test_the_same_result_three_times_is_called_out_once(make_engine, scripted, settings):
    tools = {"status": _tool("status", lambda a: ToolResult(True, "queue: 3 items at 10:41"))}
    eng = _engine(settings, make_engine, tools)
    scripted.push(*(reply("", [("status", {"q": str(i)})]) for i in range(4)), reply("Three items."), OK)
    run = await eng.wait(eng.submit("check the queue", mode="fast"))
    assert run["status"] == "completed"
    assert _recovery_kinds(eng, run["id"]).count("no_progress") == 1  # numbers that change (times) don't hide a repeat


async def test_near_identical_searches_that_find_nothing_new_are_a_loop(make_engine, scripted, settings):
    tools = {"web_search": _tool("web_search", lambda a: ToolResult(True, "no useful results"))}
    eng = _engine(settings, make_engine, tools)
    qs = ["cheap flights POS MIA", "cheap flights POS to MIA", "cheapest flights POS MIA", "flights POS MIA cheap"]
    scripted.push(*(reply("", [("web_search", {"q": q})]) for q in qs), reply("I couldn't find fares."), OK)
    run = await eng.wait(eng.submit("find flights", mode="fast"))
    kinds = _recovery_kinds(eng, run["id"])
    assert "search_loop" in kinds or "no_progress" in kinds
    assert run["status"] == "completed"


async def test_only_failures_end_with_a_blocker_report_not_the_step_limit(make_engine, scripted, settings):
    settings.max_iterations = 30
    tools = {f"t{i}": _tool(f"t{i}", _fail) for i in range(8)}
    eng = _engine(settings, make_engine, tools)
    scripted.push(*(reply("", [(f"t{i}", {"q": str(i)})]) for i in range(8)))
    run = await eng.wait(eng.submit("do the impossible thing", mode="fast"))
    assert run["status"] == "incomplete"
    assert run["result"].startswith("I stopped trying") and "What failed" in run["result"]
    assert run["verification"]["recovery"]["kind"] == "give_up"
    kinds = _recovery_kinds(eng, run["id"])
    assert kinds[0] == "failure_streak" and kinds[-1] == "give_up"
    assert run["state"]["iterations"] < 10  # stopped long before the 30-turn limit


async def test_a_healthy_task_is_never_interrupted(make_engine, scripted, settings):
    (settings.workspace / "a.txt").write_text("alpha")
    (settings.workspace / "b.txt").write_text("beta")
    eng = make_engine()
    scripted.push(reply("", [("fs_read", {"path": "a.txt"})]), reply("", [("fs_read", {"path": "b.txt"})]),
                  reply("alpha and beta"), OK)
    run = await eng.wait(eng.submit("read a.txt and b.txt", mode="fast"))
    assert run["status"] == "completed" and _recovery_kinds(eng, run["id"]) == []
    assert [t["ok"] for t in run["state"]["trail"]] == [True, True]


async def test_one_failure_then_success_is_normal_recovery_not_an_intervention(make_engine, scripted, settings):
    n = {"c": 0}

    def flaky(a):
        n["c"] += 1
        if n["c"] == 1:
            raise ToolError("couldn't reach the service")
        return ToolResult(True, "ok now")

    eng = _engine(settings, make_engine, {"flaky": _tool("flaky", flaky)})
    scripted.push(reply("", [("flaky", {"q": "1"})]), reply("", [("flaky", {"q": "1"})]), reply("Worked."), OK)
    run = await eng.wait(eng.submit("try it", mode="fast"))
    assert run["status"] == "completed" and _recovery_kinds(eng, run["id"]) == []


async def test_a_set_aside_tool_needing_approval_never_raises_an_approval_card(make_engine, scripted, settings):
    tools = {"send_it": _tool("send_it", _fail, Risk.EXTERNAL), "look": _tool("look", lambda a: ToolResult(True, "x"))}
    eng = _engine(settings, make_engine, tools)
    state = {"avoid": ["send_it"], "failures": {}, "trail": []}
    from atlas_core.providers.base import ToolCall

    rid = eng.db.create_run(objective="x", mode="fast", autonomy="autonomous", conversation_id=None, state=state, status="running")
    out = await eng._execute(rid, ToolCall("c1", "send_it", {"q": "1"}), Risk.EXTERNAL, approved=False, state=state)
    assert out.startswith("BLOCKED") and eng.db.list_approvals("pending") == []
    assert state["trail"][-1]["ok"] is False


# ----------------------------------------------------------------------- unit: the rules themselves
def _st(*items):
    s = {}
    for tool, q, ok, out in items:
        recovery.record(s, tool, {"q": q}, ok, out)
    return s


def test_nothing_in_the_trail_means_nothing_to_say():
    assert recovery.assess({}) is None and recovery.assess({"trail": []}) is None


@pytest.mark.parametrize("n, expect", [(2, None), (3, "tool_struggling")])
def test_struggling_starts_at_three_failures(n, expect):
    s = _st(*[("click", f"x{i}", False, "nope") for i in range(n)], ("look", "", True, "fine"))
    iv = recovery.assess(s)
    assert (iv.kind if iv else None) == expect


def test_a_raised_kind_is_not_raised_twice():
    s = _st(*[("click", f"x{i}", False, "nope") for i in range(3)], ("look", "", True, "fine"))
    iv = recovery.assess(s)
    recovery.mark(s, iv)
    assert recovery.assess(s) is None and s["avoid"] == ["click"]


def test_streak_then_give_up_only_after_the_streak_was_raised():
    s = _st(*[(f"t{i}", "", False, "err") for i in range(6)])
    iv = recovery.assess(s)
    assert iv.kind == "failure_streak"  # not give_up straight away: the model gets one chance to change course
    recovery.mark(s, iv)
    assert recovery.assess(s).kind == "give_up"


def test_numbers_in_results_do_not_make_them_different():
    assert recovery._sig("3 items at 10:41") == recovery._sig("3 items at 10:42")
    assert recovery._sig("3 items") != recovery._sig("no items")


@pytest.mark.parametrize("a, b, same", [
    ("cheap flights POS MIA", "cheap flights POS to MIA", True),
    ("weather in Port of Spain", "Apple stock price today", False),
    ("", "", True),
    ("Atlas", "atlas", True),
])
def test_similar_queries(a, b, same):
    assert recovery._similar(a, b) is same


def test_searches_that_found_new_pages_are_not_a_loop():
    s = {}
    for i in range(4):
        recovery.record(s, "web_search", {"q": "flights POS MIA"}, True, f"page {chr(65 + i)} different text {i}", new_sources=1)
    iv = recovery.assess(s)
    assert iv is None or iv.kind != "search_loop"


def test_the_trail_is_capped():
    s = {}
    for i in range(recovery.TRAIL_KEEP + 25):
        recovery.record(s, "t", {"q": str(i)}, True, str(i))
    assert len(s["trail"]) == recovery.TRAIL_KEEP


def test_blocker_report_lists_what_failed_and_what_was_found():
    s = _st(("a", "first try", False, "x"), ("b", "", False, "y"))
    text = recovery.blocker_report(s, "- web: a fact")
    assert "- a (first try)" in text and "- b" in text and "a fact" in text and "Nothing further was changed" in text


def test_summary_counts_interventions_by_kind():
    steps = [{"kind": "recovery", "payload": {"kind": "no_progress"}}, {"kind": "tool"},
             {"kind": "recovery", "payload": {"kind": "no_progress"}}, {"kind": "recovery", "payload": {"kind": "give_up"}}]
    assert recovery.summary(steps) == {"interventions": 3, "kinds": {"no_progress": 2, "give_up": 1}}
