"""Routines: saved step lists that run on request or by themselves once a day."""

import datetime as dt

import pytest
from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.config import Settings
from atlas_core.providers.scripted import ScriptedProvider

H = {"x-atlas-client": "1"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    env = tmp_path / "atlas.env"
    env.write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws")})
    with TestClient(create_app(s, provider=ScriptedProvider())) as c:
        yield c


def test_save_run_schedule_and_reset(client):
    c = client
    eng = c.app.state.engine
    assert c.post("/api/routines", json={"name": "Good morning", "steps": ["weather", "my plan for today"], "at": "7:30"}, headers=H).status_code == 200
    assert c.post("/api/routines", json={"name": "Bad", "steps": ["x"], "at": "25:00"}, headers=H).status_code == 400
    c.post("/api/routines", json={"name": "good morning", "steps": ["weather", "plan", "play music"]}, headers=H)  # same name: replaced
    rows = c.get("/api/routines").json()
    assert len(rows) == 1 and rows[0]["steps"][-1] == "play music" and rows[0]["at"] == ""
    r = c.post("/api/routines/run", json={"name": "morning"}, headers=H).json()
    assert r["routine"]["name"] == "good morning" and "1. weather" in eng.db.get_run(r["run_id"])["objective"]
    assert c.post("/api/routines/run", json={"name": "nope"}, headers=H).status_code == 404
    c.post("/api/routines", json={"name": "Wind down", "steps": ["dim the lights"], "at": "22:00"}, headers=H)
    at = dt.datetime.now().replace(hour=22, minute=5)
    assert [x["name"] for x in eng.routines.due(at)] == ["Wind down"] and eng.routines.due(at) == []  # once a day
    assert eng.routines.due(at.replace(hour=23)) == []
    assert {"routine_save", "routine_run", "routine_list", "routine_delete"} <= set(eng.tools)
    c.post("/api/profile/reset", json={"wipe_personal": True}, headers=H)
    assert c.get("/api/routines").json() == []


def test_focus_session_sets_call_availability_and_ends_with_a_notice(client):
    c = client
    eng = c.app.state.engine
    assert c.get("/api/focus").json()["focus"] is None
    assert c.post("/api/focus", json={"minutes": 999}, headers=H).status_code == 422
    f = c.post("/api/focus", json={"minutes": 25, "label": "Deep work"}, headers=H).json()["focus"]
    assert f["label"] == "Deep work" and f["until"] > f["start"]
    call = c.post("/api/callassist/practice", json={"scenario": "stranger"}, headers=H).json()
    assert call["availability"] == "dnd"
    assert c.post("/api/focus", json={"minutes": 0}, headers=H).json()["focus"] is None
    assert c.get("/api/focus").json()["focus"] is None
    call = c.post("/api/callassist/practice", json={"scenario": "stranger"}, headers=H).json()
    assert call["availability"] == "busy"
    # A session that has run out ends with one notice.
    eng.focus.start(1, "Reading")
    eng.db.set_kv("focus", {**eng.db.get_kv("focus"), "until": 1.0})
    due = c.get("/api/reminders/due").json()["due"]
    assert any(d.get("id") == "focus" and "Reading" in d["text"] for d in due)
    assert not any(d.get("id") == "focus" for d in c.get("/api/reminders/due").json()["due"])
    assert {"focus_start", "focus_stop"} <= set(eng.tools)


def test_now_lists_timers_focus_and_routines(client):
    c = client
    eng = c.app.state.engine
    t = eng.timers.add(300, "Tea")
    eng.timers.add(600, "Pasta")
    c.post("/api/focus", json={"minutes": 10, "label": "Writing"}, headers=H)
    c.post("/api/routines", json={"name": "Good morning", "steps": ["weather"]}, headers=H)
    now = c.get("/api/now").json()
    assert [x["label"] for x in now["timers"]] == ["Tea", "Pasta"] and now["focus"]["label"] == "Writing"
    assert now["routines"][0]["name"] == "Good morning" and now["at"] > 0
    assert c.delete(f"/api/timers/{t['id']}", headers=H).json()["cancelled"][0]["label"] == "Tea"
    assert c.delete("/api/timers/all", headers=H).status_code == 400  # one timer at a time from the screen
    assert [x["label"] for x in c.get("/api/now").json()["timers"]] == ["Pasta"]


def test_skills_are_versioned_and_controlled(client):
    """Every change keeps the old version, roll back works, and Atlas must ask before changing a skill that exists."""
    c = client
    eng = c.app.state.engine
    rt = eng.routines
    v1 = rt.save("Work start", ["open my email", "show my plan"])
    assert v1["version"] == 1
    assert rt.save("Work start", ["open my email", "show my plan"])["version"] == 1  # nothing changed, no new version
    v2 = rt.save("work start", ["show my plan", "send the team a hello message"])
    assert v2["version"] == 2 and v2["needs_approval"] == [2]
    h = c.get("/api/routines/work start/history").json()
    assert [v["version"] for v in h["versions"]] == [1, 2] and h["current"] == 2
    back = c.post("/api/routines/work start/rollback/1", headers=H).json()
    assert back["steps"] == ["open my email", "show my plan"] and back["version"] == 3
    assert c.post("/api/routines/work start/rollback/9", headers=H).status_code == 404
    # Atlas's own tool: a new skill is personal (allowed), changing an existing one is destructive (always asks).
    from atlas_core.security import Risk
    t = eng.tools["routine_save"]
    assert t.risk({"name": "Work start"}) == Risk.DESTRUCTIVE
    assert t.risk({"name": "Brand new"}) == Risk.PERSONAL
    assert eng.tools["routine_rollback"].risk({"name": "x", "version": 1}) == Risk.DESTRUCTIVE
    # Secrets and attempts to switch off approvals are refused.
    import pytest as _pt
    from atlas_core.tools import ToolError
    with _pt.raises(ToolError):
        rt.save("Leak", ["use api_key=abc123 to log in"])
    with _pt.raises(ToolError):
        rt.save("Sneaky", ["buy it without asking"])
    # Deleting keeps the versions, so the skill can come back.
    rt.delete("work start")
    assert rt.find_exact("work start") is None and len(rt.history("work start")) == 3
    assert rt.rollback("work start", 2)["steps"][-1] == "send the team a hello message"
