"""Situation Engine: failures are named from facts, the model is told the allowed next steps, the Black Box shows it."""

from __future__ import annotations

import pytest

from atlas_core.config import Settings
from atlas_core.db import Database
from atlas_core.engine import Engine
from atlas_core.providers import ModelRouter
from atlas_core.providers.base import ToolCall
from atlas_core.providers.scripted import ScriptedProvider
from atlas_core.security import AuditLog, Redactor, Risk
from atlas_core.situation import black_box, classify
from atlas_core.tools import Tool, ToolError, ToolResult, _obj

TOOLS = {"computer_observe", "computer_find", "computer_launch", "browser_open", "fs_search", "recall"}


@pytest.mark.parametrize("err,kind", [
    ("Error: Element e12 no longer exists (the UI changed). Observe again.", "ui_changed"),
    ("Error: No installed application matches 'spotfy'. Installed apps that might fit: Spotify", "app_missing"),
    ("Error: Windows blocked the input (the target may be running as administrator, or the screen is locked).", "input_blocked"),
    ("Error: Access denied: C:/Windows is outside the readable folders.", "blocked_by_policy"),
    ("Error: Couldn't reach that page (ConnectError). Check the address and the internet connection.", "no_network"),
    ("Error: Groq answered 429 Too Many Requests", "brain_busy"),
    ("Error: C:/x/report.docx does not exist.", "not_found"),
    ("Error: The time must be like 07:30.", "bad_input"),
    ("Error: something odd", "unknown"),
])
def test_rules_name_the_failure(err, kind):
    assert classify("tool", err, TOOLS).kind == kind


def test_alternatives_only_name_tools_atlas_has_and_not_the_failed_one():
    s = classify("computer_find", "Error: Element e3 changed: expected name 'Save' but found 'Open'. Observe again.", TOOLS)
    assert s.kind == "ui_changed" and not s.repeat_ok
    assert any("observe the window again" in a for a in s.alternatives)
    assert not any("by its name instead" in a for a in s.alternatives)  # that was computer_find, which just failed
    s = classify("computer_launch", "No installed application matches 'x'.", {"computer_launch"})
    assert all("browser" not in a for a in s.alternatives)  # no browser tool available, so not suggested
    assert "Repeating the identical action won't help" in s.note()
    assert classify("weather", "The weather service didn't answer (ConnectTimeout).", set()).repeat_ok


@pytest.mark.asyncio
async def test_engine_adds_the_note_and_records_a_situation_step(tmp_path):
    env = {"ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "ASSISTANT_DATA_DIR": str(tmp_path / "data"),
           "ASSISTANT_COMPUTER_CONTROL": "0", "ASSISTANT_BROWSER": "0"}
    s = Settings.from_env(env)
    db = Database(s.db_path)
    e = Engine(s, db, AuditLog(db, Redactor([])), ModelRouter(s, override=ScriptedProvider()))
    calls = {"n": 0}

    async def flaky(a):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ToolError("Element e4 no longer exists (the UI changed). Observe again.")
        return ToolResult(True, "clicked", {"verified": True})
    e.tools["fake_click"] = Tool("fake_click", "click", _obj({}, []), lambda a: Risk.READ, flaky, "computer")
    rid = e.submit("click save", mode="fast")
    await e.wait(rid, timeout=10)
    state = db.get_run(rid)["state"]
    out = await e._execute(rid, ToolCall("c1", "fake_click", {}), Risk.READ, False, state)
    assert out.startswith("FAILED.") and "SITUATION: ui changed" in out and "Safe next steps" in out
    out2 = await e._execute(rid, ToolCall("c2", "fake_click", {"retry": 1}), Risk.READ, False, state)
    assert out2 == "clicked"

    box = black_box(db.steps(rid))
    acts = [t for t in box["timeline"] if t["type"] == "action" and t["summary"].startswith("fake_click")]
    assert acts[0]["situation"]["kind"] == "ui_changed" and acts[0]["recovered_by"].startswith("fake_click ok")
    assert acts[1]["recovery"] and box["unrecovered"] == 0 and box["counts"]["recovered"] >= 1


def test_blackbox_endpoint(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from atlas_core.api import create_app
    (tmp_path / "atlas.env").write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(tmp_path / "atlas.env"))
    env = {"ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "ASSISTANT_DATA_DIR": str(tmp_path / "data"),
           "ASSISTANT_COMPUTER_CONTROL": "0", "ASSISTANT_BROWSER": "0"}
    with TestClient(create_app(Settings.from_env(env), provider=ScriptedProvider())) as c:
        rid = c.post("/api/runs", json={"objective": "what time is it", "mode": "fast"}, headers={"x-atlas-client": "1"}).json()["run_id"]
        body = c.get(f"/api/runs/{rid}/blackbox").json()
        assert set(body) == {"timeline", "counts", "unrecovered"}
        assert c.get("/api/runs/nope/blackbox").status_code == 404


@pytest.mark.asyncio
async def test_steering_a_running_task(tmp_path):
    from atlas_core.engine import EngineError
    env = {"ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "ASSISTANT_DATA_DIR": str(tmp_path / "data"),
           "ASSISTANT_COMPUTER_CONTROL": "0", "ASSISTANT_BROWSER": "0"}
    s = Settings.from_env(env)
    db = Database(s.db_path)
    script = ScriptedProvider()
    e = Engine(s, db, AuditLog(db, Redactor([])), ModelRouter(s, override=script))
    rid = e.submit("what time is it", mode="fast")
    await e.wait(rid, timeout=10)
    with pytest.raises(EngineError):
        e.steer(rid, "use Edge instead")  # finished tasks can't be steered

    rid = e.submit("open the report", mode="fast")
    db.update_run(rid, status="running")
    assert e.steer(rid, "no, use Edge instead") == "queued"
    run = db.get_run(rid)
    run["state"]["phase"] = "act"
    await e._act(run)
    said = [m["content"] for m in script.calls[-1]["messages"] if m["role"] == "user"] if isinstance(script.calls[-1].get("messages"), list) else []
    assert any("use Edge instead" in str(c) for c in said) or any("use Edge instead" in str(m) for m in run["state"]["messages"])
    assert any(st["kind"] == "steer" for st in db.steps(rid))

    rid2 = e.submit("tidy downloads", mode="fast")
    db.update_run(rid2, status="running")
    assert e.steer(rid2, "stop") == "cancelled"
