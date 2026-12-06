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


def test_notes_at_the_right_time_and_routines(tmp_path):
    from atlas.builtin import Memory

    cal = Calendar(tmp_path / "calendar.json")
    cal.add("Dentist", NOW + timedelta(hours=1), location="Dr Ali, St Clair")
    cal.add("Band practice", NOW + timedelta(hours=8))  # too far off
    m = Memory(tmp_path / "memory.json")
    m.add("For the dentist: bring the insurance card")
    m.add("Dr Ali prefers payment by cheque")
    m.add("Likes teal")
    ts = NOW.timestamp()
    asks = [(ts - 9 * 86400, "Give me the weather and the news headlines for Port of Spain"),
            (ts - 5 * 86400, "give me the weather and news headlines for port of spain please"),
            (ts - 86400, "Weather and news headlines for Port of Spain"),
            (ts - 3600, "What's 2+2?")]
    got = suggestions(tmp_path, [], cal, NOW, memory=m, requests=asks, workflows=[])
    notes = next(g for g in got if g["kind"] == "notes")
    assert notes["text"].startswith("Before Dentist at 09:30, you told Atlas: ")
    assert "insurance card" in notes["text"] and "cheque" in notes["text"] and "teal" not in notes["text"]
    routine = next(g for g in got if g["kind"] == "routine")
    assert "3 times on 3 days" in routine["text"] and routine["ask"].startswith("Save this as a workflow:")
    assert not any(g["kind"] == "routine" for g in suggestions(tmp_path, [], cal, NOW, memory=m, requests=asks,
                                                               workflows=["Port of Spain weather and news"]))
    same_day = [(ts - 60 * k, "weather and news for Port of Spain") for k in range(5)]
    assert not any(g["kind"] == "routine" for g in suggestions(tmp_path, [], cal, NOW, requests=same_day))


def test_best_hours_from_the_activity_log(tmp_path):
    from atlas.suggest import best_hours

    log = tmp_path / "activity.log"
    base = datetime(2026, 12, 1)
    rows = [{"at": (base + timedelta(days=d, hours=h, minutes=5)).timestamp(), "action": "tool.run"}
            for d in range(10) for h in (9, 9, 10, 15)]
    log.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    text = best_hours(log, now=(base + timedelta(days=11)).timestamp())
    assert text == "You get the most done with Atlas between 09:00 and 11:00 (75% of your activity)."
    assert best_hours(tmp_path / "missing.log") == ""


def test_the_idle_jobs_run_once_a_day_with_a_weekly_check(tmp_path, monkeypatch):
    import asyncio
    import time

    from atlas.server import create_app, idle_jobs

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    app = create_app()
    now = time.time()
    app.state.last_activity = now - 60
    assert asyncio.run(idle_jobs(app, now)) is None  # someone is using Atlas
    app.state.last_activity = now - 3600
    done = asyncio.run(idle_jobs(app, now))
    assert done["weekly_check"].endswith("self-checks passed")
    assert asyncio.run(idle_jobs(app, now + 3600)) is None  # once a day
    later = asyncio.run(idle_jobs(app, now + 86400))
    assert later is not None and "weekly_check" not in later  # the check-up is weekly
    assert '"tidy.done"' in (tmp_path / "data" / "activity.log").read_text(encoding="utf-8")


def test_the_teach_me_style():
    from atlas import talkstyle

    assert "Next time, you can:" in talkstyle.instructions("teach") and talkstyle.normalise("teach") == "teach"


def test_the_deadline_guardian(tmp_path):
    ts = NOW.timestamp()
    write(tmp_path / "goals.json", [
        {"goal": "Finish chapter 3", "progress": 30, "by": "2026-12-09", "at": ts - 86400},
        {"goal": "File taxes", "progress": 50, "by": "2026-12-01", "at": ts - 86400},
        {"goal": "Learn steelpan", "progress": 90, "by": "2026-12-08", "at": ts},  # nearly done: no nag
        {"goal": "Read more", "progress": 10, "by": "someday", "at": ts}])  # a date Atlas cannot read: no guess
    got = [g for g in suggestions(tmp_path, [], Calendar(tmp_path / "c.json"), NOW) if g["kind"] == "deadline"]
    assert [g["text"] for g in got] == ['"Finish chapter 3" is due in 2 day(s) and is 30% done.',
                                        '"File taxes" was due 2026-12-01 and is 50% done.']


def test_what_changed_today_and_copy_my_log(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "s" * 30)
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        app.state.audit("tool.run", {"tool": "files_write", "arguments": {"path": "notes.txt"}})
        app.state.audit("tool.done", {"tool": "memory_save", "ok": True, "output": "Remembered"})
        app.state.audit("mission.started", {"id": "m1"})
        t = c.get("/api/today").json()
        assert t["files"] == ["notes.txt"] and t["memories"] == 1 and t["missions_started"] == 1
        (tmp_path / "data" / "atlas.log").write_text("started\nusing key gsk_" + "s" * 30 + "\n", encoding="utf-8")
        log = c.get("/api/log").text
        assert log.startswith("Atlas ") and "started" in log and "gsk_sss" not in log  # keys removed
