"""Skills that learn from outcomes: proposals from tasks that worked, trust from run records, repair and retirement.

The rules being tested: Atlas may *propose* a skill, but only the person can accept it (API, never a model tool);
a skill's trust comes from how its current version actually did; a failing version is flagged; a retired skill
doesn't run; and a skill still can't hold secrets or switch off approvals.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from atlas_core.db import Database
from atlas_core.providers.scripted import reply
from atlas_core.routines import Routines, build_routine_tools
from atlas_core.tools import ToolError

OK = reply(json.dumps({"complete": True, "confidence": 0.9, "issues": []}))
BAD = reply(json.dumps({"complete": False, "confidence": 0.2, "issues": ["missing"]}))


@pytest.fixture
def rt(tmp_path):
    db = Database(tmp_path / "a.db")
    yield Routines(db)
    db.close()


def _steps(*tools, ok=True):
    return [{"kind": "tool", "payload": {"tool": t, "arguments": {"path": f"{t}.txt"}, "ok": ok}} for t in tools]


def _run(**kw):
    base = {"id": "run_x", "status": "completed", "objective": "Tidy my notes, then list them!", "verification": {"complete": True},
            "state": {}}
    base.update(kw)
    return base


# ---------------------------------------------------------------- trust from the record
def test_a_new_skill_is_on_trial_then_trusted_after_two_good_runs(rt):
    r = rt.save("morning", ["weather", "my day"])
    assert rt.trust(r) == "trial"
    rt.outcome("morning", 1, "completed")
    assert rt.trust(rt.find_exact("morning")) == "trial"
    rt.outcome("morning", 1, "completed")
    assert rt.stats("morning") == {"name": "morning", "version": 1, "trust": "trusted", "runs": 2, "ok": 2, "failed": 0,
                                   "last": rt.stats("morning")["last"]}


def test_two_failures_in_a_row_need_repair_and_a_new_version_starts_fresh(rt):
    rt.save("morning", ["weather"])
    rt.outcome("morning", 1, "failed")
    rt.outcome("morning", 1, "incomplete")
    assert rt.trust(rt.find_exact("morning")) == "needs_repair"
    rt.save("morning", ["weather for Port of Spain"])  # the repair is a new version
    assert rt.trust(rt.find_exact("morning")) == "trial"
    assert rt.stats("morning")["runs"] == 0


def test_a_success_breaks_the_failure_streak(rt):
    rt.save("m", ["a"])
    for st in ("failed", "completed", "failed"):
        rt.outcome("m", 1, st)
    assert rt.trust(rt.find_exact("m")) == "trial"


def test_rolling_back_a_broken_version_gives_back_the_old_steps(rt):
    rt.save("m", ["a"])
    rt.save("m", ["broken"])
    rt.outcome("m", 2, "failed")
    rt.outcome("m", 2, "failed")
    r = rt.rollback("m", 1)
    assert r["steps"] == ["a"] and r["version"] == 3 and rt.trust(r) == "trial"


# ---------------------------------------------------------------- retirement
async def test_a_retired_skill_does_not_run_and_is_not_scheduled(rt):
    import datetime as dt

    rt.save("m", ["a"], at="07:30")
    rt.retire("m")
    tools = build_routine_tools(rt)
    with pytest.raises(ToolError, match="retired"):
        await tools["routine_run"].run({"name": "m"})
    assert rt.due(dt.datetime(2026, 11, 28, 7, 31)) == []
    assert rt.trust(rt.find_exact("m")) == "retired"
    assert any(v.get("retired") for v in rt._all_history()["m"])


async def test_saving_a_retired_skill_again_brings_it_back(rt):
    rt.save("m", ["a"])
    rt.retire("m")
    r = rt.save("m", ["a", "b"])
    assert not r.get("retired") and rt.trust(r) == "trial"


def test_retiring_needs_approval_and_stats_does_not():
    from atlas_core.security import Risk

    tools = build_routine_tools(Routines.__new__(Routines))
    assert tools["routine_retire"].risk({}) == Risk.DESTRUCTIVE
    assert tools["routine_stats"].risk({}) == Risk.READ


async def test_running_a_failing_skill_warns_the_model(rt):
    rt.save("m", ["a"])
    rt.outcome("m", 1, "failed")
    rt.outcome("m", 1, "failed")
    out = await build_routine_tools(rt)["routine_run"].run({"name": "m"})
    assert "WARNING" in out.output and out.data["skill"] == {"name": "m", "version": 1}


# ---------------------------------------------------------------- proposals
def test_a_clean_multistep_task_becomes_a_proposal(rt):
    p = rt.propose_from_run(_run(), _steps("fs_list", "fs_read"))
    assert p["state"] == "proposed" and p["steps"] == ["Use fs_list with path fs_list.txt", "Use fs_read with path fs_read.txt"]
    assert p["name"] == "Tidy my notes then list them"
    assert rt.all() == []  # proposed only: not a usable skill


@pytest.mark.parametrize("run, steps", [
    (_run(status="incomplete"), _steps("a", "b")),
    (_run(verification={"complete": False}), _steps("a", "b")),
    (_run(), _steps("a")),  # one step is not a procedure
    (_run(), _steps("a", "b", ok=False)),  # needed recovering
    (_run(), _steps("more_tools", "current_time", "fs_read")),  # only one real step
    (_run(state={"skill": {"name": "m"}}), _steps("a", "b")),  # already running a skill
    (_run(state={"parent": "run_p"}), _steps("a", "b")),  # helper part of a bigger job
])
def test_what_is_not_proposed(rt, run, steps):
    assert rt.propose_from_run(run, steps) is None


def test_the_same_procedure_is_proposed_once(rt):
    assert rt.propose_from_run(_run(), _steps("a", "b"))
    assert rt.propose_from_run(_run(id="run_y"), _steps("a", "b")) is None
    assert len(rt.proposals()) == 1


def test_a_step_holding_a_key_is_never_proposed(rt):
    steps = [{"kind": "tool", "payload": {"tool": "x", "arguments": {"t": "api_key=abc"}, "ok": True}},
             {"kind": "tool", "payload": {"tool": "y", "arguments": {}, "ok": True}}]
    assert rt.propose_from_run(_run(), steps) is None


def test_accepting_saves_a_trial_skill_and_declining_drops_it(rt):
    a = rt.propose_from_run(_run(), _steps("a", "b"))
    b = rt.propose_from_run(_run(id="r2", objective="Other job"), _steps("c", "d"))
    saved = rt.decide_proposal(a["id"], True, "notes tidy")
    assert saved["name"] == "notes tidy" and rt.trust(saved) == "trial"
    assert rt.decide_proposal(b["id"], False) is None
    assert rt.proposals() == [] and [r["name"] for r in rt.all()] == ["notes tidy"]
    with pytest.raises(ToolError):
        rt.decide_proposal(a["id"], True)  # already decided


def test_accepting_under_a_taken_name_is_refused(rt):
    rt.save("x", ["a"])
    p = rt.propose_from_run(_run(objective="x"), _steps("a", "b"))
    with pytest.raises(ToolError, match="already exists"):
        rt.decide_proposal(p["id"], True, "x")


def test_no_model_tool_can_accept_a_proposal():
    names = set(build_routine_tools(Routines.__new__(Routines)))
    assert not any("accept" in n or "proposal" in n for n in names)


# ---------------------------------------------------------------- through the engine
async def test_a_finished_task_proposes_a_skill_and_a_skill_run_is_counted(make_engine, scripted, settings):
    (settings.workspace / "a.txt").write_text("alpha")
    eng = make_engine()
    scripted.push(reply("", [("fs_list", {"path": "."})]), reply("", [("fs_read", {"path": "a.txt"})]), reply("alpha"))
    run = await eng.wait(eng.submit("look at my files", mode="fast"))
    assert run["status"] == "completed"
    [p] = eng.routines.proposals()
    assert [s for s in eng.db.steps(run["id"]) if s["kind"] == "skill_proposed"]

    eng.routines.decide_proposal(p["id"], True, "file look")
    scripted.push(reply("", [("routine_run", {"name": "file look"})]), reply("", [("fs_list", {"path": "."})]),
                  reply("Done both steps."))
    run2 = await eng.wait(eng.submit("run file look", mode="fast"))
    assert run2["state"]["skill"] == {"name": "file look", "version": 1}
    assert eng.routines.stats("file look")["runs"] == 1 and eng.routines.stats("file look")["ok"] == 1
    assert len(eng.routines.proposals()) == 0  # running a skill doesn't propose another


async def test_a_routine_started_from_the_app_is_counted_too(make_engine, scripted):
    eng = make_engine()
    r = eng.routines.save("m", ["say hi"])
    scripted.push(reply("Hi."))
    run = await eng.wait(eng.submit(eng.routines.objective(r), mode="fast"))
    assert run["status"] == "completed" and eng.routines.stats("m")["runs"] == 1


def test_api_lists_skills_and_only_the_person_decides(settings, tmp_path):
    from atlas_core.api import create_app
    from atlas_core.providers import ScriptedProvider

    app = create_app(settings, provider=ScriptedProvider())
    with TestClient(app) as c:
        h = {"x-atlas-client": "1"}
        eng = app.state.engine
        p = eng.routines.propose_from_run(_run(), _steps("a", "b"))
        got = c.get("/api/skills", headers=h).json()
        assert got["proposals"][0]["id"] == p["id"]
        now = c.get("/api/now", headers=h).json()
        assert now["skill_proposals"][0]["id"] == p["id"]
        assert c.post(f"/api/skills/proposals/{p['id']}", json={"accept": True, "name": "kept"}, headers=h).status_code == 200
        assert [s["name"] for s in c.get("/api/skills", headers=h).json()["skills"]] == ["kept"]
        assert c.post(f"/api/skills/proposals/{p['id']}", json={"accept": True}, headers=h).status_code == 400
        assert c.post("/api/routines/kept/retire", headers=h).status_code == 200
        assert c.get("/api/now", headers=h).json()["routines"] == []
        assert any(e["action"] == "skill.accept" for e in eng.audit.entries())
