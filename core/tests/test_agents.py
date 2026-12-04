"""The ten named agents: who gets which request, and the Strategy agent handing parts to others (simulated brains)."""

import json

import pytest

from atlas_core.agents import AGENTS, build_agent_tools, pick, set_current_run, reset_current_run, stats
from atlas_core.providers.base import LLMResponse
from atlas_core.providers.scripted import reply
from atlas_core.toolpick import groups_for
from atlas_core.tools import ToolError


def test_there_are_ten_named_agents():
    assert [a.name.split()[0] for a in AGENTS.values()] == [
        "Research", "Computer", "Browser", "Coding", "File", "Memory", "Productivity", "System", "Communication", "Strategy"]


@pytest.mark.parametrize("text,agent", [
    ("what's the population of Trinidad and Tobago", None),
    ("how is the stock market doing today", "research"),
    ("open notepad and type hello", "computer"),
    ("find my pdf about pineapple recipes", "file"),
    ("remember my favourite colour is teal", "memory"),
    ("add milk to my shopping list", "productivity"),
    ("how much disk space and battery do I have", "system"),
    ("read my unread email", "communication"),
    ("check the news, add a dentist appointment to my calendar on Friday and email my brother the plan", "strategy"),
])
def test_each_request_goes_to_the_right_agent(text, agent):
    a = pick(groups_for(text), len(text.split()))
    assert (a.key if a else None) == agent


class Brains:
    """A fake brain that answers by which agent the task was given to, so parallel parts can't get mixed up."""

    name = "scripted"

    def __init__(self):
        self.calls = []

    async def complete(self, messages, *, model, tools=None, temperature=0.3, json_mode=False, on_text=None) -> LLMResponse:
        system = messages[0].content
        names = [t.name for t in tools or []]
        self.calls.append({"system": system, "tools": names})
        if json_mode:
            if "PLANNER" in system:
                return reply(json.dumps({"steps": ["split", "delegate", "combine"], "uncertainty": "low"}))
            return reply(json.dumps({"complete": True, "confidence": 0.9, "issues": []}))
        done = [m for m in messages if m.role == "tool"]
        if "Strategy agent" in system:
            if not done:
                assert "delegate" in names
                return reply("", [("delegate", {"tasks": [
                    {"agent": "research", "task": "Check today's news headlines"},
                    {"agent": "productivity", "task": "Add a dentist appointment on Friday at 10:00"}]})])
            return reply("Done. News: calm day. Dentist is on Friday at 10:00.")
        assert "delegate" not in names  # helpers never get the delegate tool
        if "Research agent" in system:
            return reply("Cheapest: BW 484 [1]." if "flight" in messages[-1].content else "Headlines: a calm day [1].")
        if "Productivity agent" in system:
            return reply("Added: dentist, Friday 10:00.")
        return reply("ok")


async def test_strategy_agent_hands_parts_to_specialists_in_parallel(make_engine):
    brains = Brains()
    eng = make_engine(brains)
    rid = eng.submit("check the news, add a dentist appointment to my calendar on Friday and email my brother the plan", mode="deep")
    run = await eng.wait(rid, 30)
    assert run["status"] == "completed", run
    assert run["state"]["agent"] == "strategy" and "Friday" in run["result"]
    kids = [r for r in eng.db.list_runs(limit=20) if (r["state"] or {}).get("parent") == rid]
    assert sorted(k["state"]["agent"] for k in kids) == ["productivity", "research"]
    assert all(k["status"] == "completed" for k in kids)
    tool_out = [s for s in eng.db.steps(rid) if s["kind"] == "tool"][0]
    assert "[Research agent]" in tool_out["payload"]["output"] and "[Productivity agent]" in tool_out["payload"]["output"]
    board = {a["key"]: a for a in stats(eng.db.list_runs(limit=50))}
    assert board["strategy"]["tasks"] == 1 and board["research"]["completed"] == 1


async def test_agent_mode_uses_the_strategy_agent(make_engine):
    eng = make_engine(Brains())
    run = await eng.wait(eng.submit("check the news and add a dentist appointment", mode="agent"), 30)
    assert run["state"]["agent"] == "strategy" and run["status"] == "completed"


async def test_a_helper_cannot_delegate_again():
    runs = {"p": {"state": {"parent": "top"}}}
    t = build_agent_tools(lambda *a, **k: "x", None, runs.get)["delegate"]
    tok = set_current_run("p")
    try:
        with pytest.raises(ToolError, match="can't delegate"):
            await t.run({"tasks": [{"agent": "research", "task": "x"}]})
    finally:
        reset_current_run(tok)


async def test_unknown_agent_is_refused():
    t = build_agent_tools(lambda *a, **k: "x", None, lambda r: None)["delegate"]
    with pytest.raises(ToolError, match="No agent"):
        await t.run({"tasks": [{"agent": "chef", "task": "cook"}]})


# Parts that need an earlier part's answer (the task-graph idea from Microsoft's HuggingGPT, done with checks).

class FakeRuns:
    """submit/wait stand-ins that record when each part starts and what task it was given."""

    def __init__(self, answers, fail=()):
        self.answers, self.fail = answers, set(fail)
        self.started, self.events, self.tasks = [], [], {}

    def submit(self, task, agent, parent):
        rid = f"r{len(self.started) + 1}-{agent}"
        self.started.append(agent)
        self.events.append(("start", agent))
        self.tasks[agent] = task
        return rid

    async def wait(self, rid, timeout):
        import asyncio
        agent = rid.split("-", 1)[1]
        await asyncio.sleep(0.05 if agent == "research" else 0.01)
        self.events.append(("end", agent))
        if agent in self.fail:
            return {"status": "failed", "error": "site unreachable"}
        return {"status": "completed", "result": self.answers[agent]}


async def test_a_part_waits_for_the_part_it_needs_and_gets_its_answer():
    f = FakeRuns({"research": "Cheapest: BW 484, 12 Dec, TTD 2,150.", "communication": "Draft ready for approval.",
                  "file": "Saved notes.txt"})
    t = build_agent_tools(f.submit, f.wait, lambda r: None)["delegate"]
    res = await t.run({"tasks": [
        {"agent": "research", "task": "Find the cheapest flight POS to MIA in December"},
        {"agent": "communication", "task": "Email Mum the flight details: {part 1}", "after": [1]},
        {"agent": "file", "task": "Save a note saying I'm planning a trip"}]})
    assert res.ok
    # The independent part didn't wait; the dependent one started only after research finished.
    ev = f.events
    assert ev.index(("start", "file")) < ev.index(("end", "research"))
    assert ev.index(("start", "communication")) > ev.index(("end", "research"))
    assert "BW 484" in f.tasks["communication"] and "information only" in f.tasks["communication"]
    assert "{part 1}" not in f.tasks["communication"]
    assert [d["after"] for d in res.data["delegated"]] == [[], [1], []]


async def test_after_without_a_placeholder_still_passes_the_answer_on():
    f = FakeRuns({"research": "Rain at 3 pm.", "productivity": "Reminder set."})
    t = build_agent_tools(f.submit, f.wait, lambda r: None)["delegate"]
    await t.run({"tasks": [{"agent": "research", "task": "weather today"},
                           {"agent": "productivity", "task": "remind me to take an umbrella if it rains", "after": [1]}]})
    assert "What the earlier parts found" in f.tasks["productivity"] and "Rain at 3 pm." in f.tasks["productivity"]


async def test_a_part_is_skipped_when_the_part_it_needs_fails():
    f = FakeRuns({"research": "", "communication": "sent?"}, fail={"research"})
    t = build_agent_tools(f.submit, f.wait, lambda r: None)["delegate"]
    res = await t.run({"tasks": [{"agent": "research", "task": "find the fare"},
                                 {"agent": "communication", "task": "email Mum {part 1}"}]})
    assert "communication" not in f.started  # never run on missing information
    assert [d["status"] for d in res.data["delegated"]] == ["failed", "skipped"]
    assert "needs part 1" in res.output and not res.ok


@pytest.mark.parametrize("tasks,msg", [
    ([{"agent": "research", "task": "x", "after": [1]}], "Part 1 can't wait"),
    ([{"agent": "research", "task": "x {part 2}"}, {"agent": "file", "task": "y"}], "can.t wait"),
    ([{"agent": "research", "task": "x"}, {"agent": "file", "task": "y", "after": [2]}], "earlier part"),
    ([{"agent": "research", "task": "x"}, {"agent": "file", "task": "y", "after": ["soon"]}], "part numbers"),
])
async def test_bad_or_circular_waits_are_refused_before_anything_starts(tasks, msg):
    f = FakeRuns({})
    t = build_agent_tools(f.submit, f.wait, lambda r: None)["delegate"]
    with pytest.raises(ToolError, match=msg):
        await t.run({"tasks": tasks})
    assert f.started == []


class ChainBrains(Brains):
    """The Strategy agent hands a research part and an email part that needs the research answer."""

    async def complete(self, messages, *, model, tools=None, temperature=0.3, json_mode=False, on_text=None):
        system = messages[0].content
        if json_mode or "Strategy agent" not in system:
            if not json_mode and "Communication agent" in system:
                self.calls.append({"system": system, "task": messages[-1].content})
                return reply("Draft to Mum ready: " + ("BW 484" if "BW 484" in messages[-1].content else "no flight"))
            return await super().complete(messages, model=model, tools=tools, json_mode=json_mode)
        if not [m for m in messages if m.role == "tool"]:
            return reply("", [("delegate", {"tasks": [
                {"agent": "research", "task": "Find the cheapest flight to Miami"},
                {"agent": "communication", "task": "Write Mum an email with these flight details: {part 1}", "after": [1]}]})])
        return reply("Found BW 484 and drafted the email to Mum.")


async def test_strategy_agent_chains_parts_through_the_real_engine(make_engine):
    brains = ChainBrains()
    eng = make_engine(brains)
    text = "find the cheapest flight to Miami, add it to my calendar and email Mum the flight details"
    rid = eng.submit(text, mode="agent")
    run = await eng.wait(rid, 30)
    assert run["status"] == "completed", run
    kids = {k["state"]["agent"]: k for k in eng.db.list_runs(limit=20) if (k["state"] or {}).get("parent") == rid}
    assert set(kids) == {"research", "communication"}
    assert "BW 484" in (kids["communication"]["result"] or "")
