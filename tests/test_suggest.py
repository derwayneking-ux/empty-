"""Suggestions that wait on Home (plain rules, no AI) and the proactivity dial."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from atlas.daily import Calendar
from atlas.suggest import suggestions

H = {"x-atlas-client": "1"}
NOW = datetime(2026, 12, 7, 8, 30)


def write(path, items):
    path.write_text(json.dumps(items), encoding="utf-8")


def test_suggestions_from_calendar_todos_habits_goals_and_journal(tmp_path):
    cal = Calendar(tmp_path / "calendar.json")
    cal.add("Dentist", NOW.replace(hour=10, minute=0))
    cal.add("Band practice", NOW.replace(hour=18))
    cal.add("Tomorrow's thing", NOW + timedelta(days=1))
    ts = NOW.timestamp()
    todos = [{"text": "Renew passport", "done": False, "added": ts - 9 * 86400},
             {"text": "Call Mum", "done": False, "added": ts - 4 * 86400},
             {"text": "New one", "done": False, "added": ts - 3600},
             {"text": "Finished", "done": True, "added": ts - 20 * 86400}]
    write(tmp_path / "habits.json", [{"habit": "exercise", "day": (NOW.date() - timedelta(days=d)).isoformat()}
                                     for d in (1, 2, 3)]
          + [{"habit": "reading", "day": NOW.date().isoformat()}, {"habit": "reading", "day": "2026-12-06"},
             {"habit": "piano", "day": "2026-12-06"}])  # reading: done today; piano: one day is not a streak
    write(tmp_path / "goals.json", [{"goal": "Finish the novel", "progress": 40, "at": ts - 10 * 86400},
                                    {"goal": "Save 5000", "progress": 20, "at": ts - 86400},
                                    {"goal": "Learn steelpan", "done": True, "progress": 100, "at": ts - 30 * 86400}])
    write(tmp_path / "journal.json", [{"text": "A good day", "at": ts - 8 * 86400}])
    got = suggestions(tmp_path, todos, cal, NOW)
    assert [g["kind"] for g in got] == ["calendar", "todo", "habit", "goal", "journal"]
    assert got[0]["text"] == "Today: Dentist at 10:00 (and 1 more)."
    assert got[1]["text"] == "2 to-dos have waited more than 3 days; the oldest (9 days): Renew passport."
    assert got[2]["text"] == "Keep your exercise streak going (3 days): not done today yet."
    assert got[3]["text"] == 'No progress noted on "Finish the novel" for 10 days (40% done).'
    assert got[4]["text"] == "Nothing in your journal for 8 days."
    assert all(g["ask"] for g in got)


def test_nothing_to_suggest_on_a_fresh_start(tmp_path):
    assert suggestions(tmp_path, [], Calendar(tmp_path / "calendar.json"), NOW) == []


def test_the_dial_in_the_app(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        write(tmp_path / "data" / "todos.json", [{"id": "t1", "text": "Old task", "done": False,
                                                  "added": datetime.now().timestamp() - 5 * 86400}])
        r = c.get("/api/suggestions").json()
        assert r["level"] == "normal" and r["items"][0]["kind"] == "todo"
        assert c.post("/api/settings", headers=H, json={"proactivity": "loud"}).status_code == 422
        assert c.post("/api/settings", headers=H, json={"proactivity": "quiet"}).json()["proactivity"] == "quiet"
        assert c.get("/api/suggestions").json() == {"level": "quiet", "items": []}
        # quiet: a computer-health alert is logged, not shown; a safety alert is always shown
        app.state.guardian.notify("Disk almost full")
        assert c.get("/api/alerts").json() == []
        assert '"shown": false' in (tmp_path / "data" / "activity.log").read_text(encoding="utf-8")
        c.post("/api/settings", headers=H, json={"proactivity": "eager"})
        app.state.guardian.notify("Disk almost full")
        assert [a["text"] for a in c.get("/api/alerts").json()] == ["Disk almost full"]
        c.post("/api/settings", headers=H, json={"guest": True})
        assert c.get("/api/suggestions").json()["items"] == []  # a guest is not shown the owner's things
