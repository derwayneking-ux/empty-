"""Triggers: when something happens, a saved workflow runs as a mission (whose steps still ask)."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from atlas.tools import ToolError
from atlas.triggers import FIRES_PER_HOUR, Triggers, event_of

H = {"x-atlas-client": "1"}


def wait(cond, seconds=3.0):
    """A trigger fires on Atlas's own event loop, a moment later."""
    end = time.time() + seconds
    while time.time() < end and not cond():
        time.sleep(0.02)


def test_matching_rate_limits_and_the_inbox(tmp_path):
    t = Triggers(tmp_path / "triggers.json")
    with pytest.raises(ToolError, match="Triggers can start on"):
        t.add("sunrise", "Morning")
    a = t.add("watch", "Summarise the change", "price")
    t.add("reminder", "Get ready")
    assert [x["id"] for x in t.matching("watch", "shop.example changed: the price is now 20")] == [a["id"]]
    assert t.matching("watch", "shop.example changed: new photo") == []  # the words must be there
    now = time.time()
    fired = sum(len(t.matching("watch", "price drop", now + 1)) for _ in range(FIRES_PER_HOUR + 3))
    assert fired == FIRES_PER_HOUR - 1  # one already fired above; at most FIRES_PER_HOUR an hour
    assert t.matching("watch", "price drop", now + 3700)  # an hour later it may fire again
    inbox = tmp_path / "Inbox"
    inbox.mkdir()
    (inbox / "old.pdf").write_text("x")
    assert t.new_inbox_files(inbox) == []  # the first look only notes what is there
    (inbox / "new.docx").write_text("y")
    assert t.new_inbox_files(inbox) == ["new.docx"] and t.new_inbox_files(inbox) == []
    assert event_of("guardian.alert", {"kind": "watch", "text": "x changed"}) == ("watch", "x changed")
    assert event_of("guardian.alert", {"kind": "health", "text": "disk"}) is None
    assert t.remove(a["id"]) and not t.remove(a["id"])


def test_a_trigger_starts_its_workflow_and_never_chains(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        tools = app.state.assistant.tools
        started = []

        class FakeMissions:
            def start(self, objective, note=""):
                m = {"id": f"m{len(started) + 1}", "objective": objective, "note": note}
                started.append(m)
                return m

        import asyncio

        from atlas.knowledge import Workflows

        Workflows(tmp_path / "data" / "workflows.json").save("Summarise new file", "Summarise the new file", ["Read it", "Write a summary"])
        with pytest.raises(ToolError, match="no saved workflow called that"):
            asyncio.run(tools["trigger_add"].run({"event": "inbox", "workflow": "Nothing"}))
        out = asyncio.run(tools["trigger_add"].run({"event": "inbox", "workflow": "summarise NEW file"})).output
        assert 'runs the workflow "Summarise new file"' in out
        asyncio.run(tools["trigger_add"].run({"event": "mission", "workflow": "Summarise new file"}))
        assert tools["trigger_add"].risk({}).value == "write"  # setting up automation asks first

        import atlas.server as srv

        monkeypatch.setattr(srv.Missions, "start", lambda self, objective, note="": FakeMissions().start(objective, note))
        inbox = tmp_path / "ws" / "Inbox"
        inbox.mkdir(parents=True)
        assert app.state.inbox_check() == []
        (inbox / "minutes.docx").write_text("x")
        assert app.state.inbox_check() == ["minutes.docx"]
        wait(lambda: started)
        assert len(started) == 1 and "What happened: Inbox/minutes.docx" in started[0]["objective"]
        assert "Started by trigger" in started[0]["note"]
        # the mission the trigger started finishes: no second mission (no chains, no loops)
        app.state.audit("mission.finished", {"id": started[0]["id"], "status": "done", "objective": "x"})
        assert len(started) == 1
        # another mission finishing does set off the mission trigger
        app.state.audit("mission.finished", {"id": "other", "status": "done", "objective": "weekly report"})
        wait(lambda: len(started) == 2)
        assert len(started) == 2
        # stopped: nothing fires
        c.post("/api/stop-everything", headers=H)
        (inbox / "later.pdf").write_text("y")
        app.state.inbox_check()
        time.sleep(0.3)
        assert len(started) == 2
        log = (tmp_path / "data" / "activity.log").read_text(encoding="utf-8")
        assert log.count('"trigger.fired"') == 2
        assert len(c.get("/api/triggers").json()["triggers"]) == 2
