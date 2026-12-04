"""Resuming after a crash must never repeat an action that changes something.

The engine checkpoints a run to the database between steps. Before this fix, the tool queue was popped in memory and
only written back after the tool finished, so a process that died *during* a write/send/delete left the call still
queued in the database, and the restarted Atlas ran it a second time (an approved action could run twice too).
Now every non-read action is written down as "in flight" before it starts; a restart that finds one does not run it
again and tells the model to look before trying anything (it may or may not have happened).
"""

from __future__ import annotations

import asyncio
import json

from atlas_core.engine import Engine
from atlas_core.providers.scripted import reply
from atlas_core.security import Risk
from atlas_core.tools import Tool, ToolResult

OK = reply(json.dumps({"complete": True, "confidence": 0.9, "issues": []}))
PLAN = reply(json.dumps({"steps": ["do it"], "uncertainty": "low"}))


def _tools(effects: list[str], hold: asyncio.Event, risk: Risk = Risk.WRITE):
    async def run(a):
        effects.append(a["text"])  # the side effect happens...
        await hold.wait()  # ...then the process "dies" before the tool returns
        return ToolResult(True, "done")

    async def look(a):
        return ToolResult(True, f"effects so far: {effects}")

    return {
        "side_effect": Tool("side_effect", "changes something", {"type": "object", "properties": {"text": {"type": "string"}}},
                            lambda a: risk, run),
        "look": Tool("look", "observe", {"type": "object", "properties": {}}, lambda a: Risk.READ, look),
    }


async def _crash(eng):
    await asyncio.sleep(0.05)
    for t in eng._tasks.values():
        t.cancel()
    await asyncio.sleep(0.01)


def _engine(settings, db_engine_maker, tools):
    proto = db_engine_maker()
    return Engine(settings, proto.db, proto.audit, proto.router, tools=tools)


async def test_a_crash_mid_write_is_not_repeated_on_resume(make_engine, scripted, settings):
    effects: list[str] = []
    hold = asyncio.Event()
    eng = _engine(settings, make_engine, _tools(effects, hold))
    scripted.push(PLAN, reply("", [("side_effect", {"text": "once"})]))
    rid = eng.submit("change it", mode="autonomous")
    await _crash(eng)
    assert effects == ["once"]

    hold.set()
    eng2 = _engine(settings, make_engine, _tools(effects, hold))
    scripted.push(reply("", [("look", {})]), reply("It was done once."), OK)
    assert eng2.recover() == [rid]
    run = await eng2.wait(rid)
    assert run["status"] == "completed"
    assert effects == ["once"], "the interrupted write ran again after the restart"
    tool_msgs = [m for m in run["state"]["messages"] if m["role"] == "tool"]
    assert "INTERRUPTED" in tool_msgs[0]["content"]
    assert any(s["kind"] == "recover" and "not repeated" in s["summary"] for s in eng2.db.steps(rid))


async def test_an_approved_action_cannot_run_twice_after_a_crash(make_engine, scripted, settings):
    effects: list[str] = []
    hold = asyncio.Event()
    eng = _engine(settings, make_engine, _tools(effects, hold, Risk.EXTERNAL))
    scripted.push(reply("", [("side_effect", {"text": "sent"})]))
    rid = eng.submit("send it", mode="fast")
    await eng.wait(rid)
    [appr] = eng.db.list_approvals("pending")
    eng.decide_approval(appr["id"], True)
    await _crash(eng)
    assert effects == ["sent"]

    hold.set()
    eng2 = _engine(settings, make_engine, _tools(effects, hold, Risk.EXTERNAL))
    scripted.push(reply("I can't confirm it went; please check."))
    eng2.recover()
    eng2.resume(rid)
    run = await eng2.wait(rid)
    assert effects == ["sent"], "an approved send ran a second time after the restart"
    assert run["status"] in ("completed", "incomplete")


async def test_a_read_interrupted_by_a_crash_is_simply_run_again(make_engine, scripted, settings):
    calls: list[int] = []
    hold = asyncio.Event()

    async def slow_read(a):
        calls.append(1)
        await hold.wait()
        return ToolResult(True, "read ok")

    tools = {"slow_read": Tool("slow_read", "reads", {"type": "object", "properties": {}}, lambda a: Risk.READ, slow_read)}
    eng = _engine(settings, make_engine, tools)
    scripted.push(PLAN, reply("", [("slow_read", {})]))
    rid = eng.submit("read it", mode="autonomous")
    await _crash(eng)
    hold.set()
    eng2 = _engine(settings, make_engine, tools)
    scripted.push(reply("Read it."), OK)
    eng2.recover()
    run = await eng2.wait(rid)
    assert run["status"] == "completed" and len(calls) == 2  # reading twice is harmless, so it is retried
