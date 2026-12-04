"""Everyday help: to-dos and reminders, calendar (own events plus an ICS feed), memory and notes, email."""

import datetime as dt
import email
import email.policy
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.config import Settings
from atlas_core.providers.scripted import reply
from atlas_core.security import Autonomy, Decision, Risk, decide
from atlas_core.tools import ToolError
from atlas_core.tools.personal import Personal, _summarise, clean_addresses, parse_ics, parse_when

H = {"x-atlas-client": "1"}

ICS = """BEGIN:VCALENDAR\r
BEGIN:VEVENT\r
UID:abc-1@example\r
SUMMARY:Dentist\\, Dr. Ali\r
LOCATION:Port of Spain\r
DTSTART:{start}\r
DTEND:{end}\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:weekly@example\r
SUMMARY:Gym with a very long title that is folded\r
  onto two lines\r
DTSTART;VALUE=DATE:{day}\r
RRULE:FREQ=WEEKLY\r
END:VEVENT\r
END:VCALENDAR\r
"""


def _ics_for_today() -> str:
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    start = now + dt.timedelta(minutes=30)
    return ICS.format(start=start.strftime("%Y%m%dT%H%M%SZ"), end=(start + dt.timedelta(hours=1)).strftime("%Y%m%dT%H%M%SZ"),
                      day=dt.date.today().strftime("%Y%m%d"))


def test_personal_changes_are_allowed_in_copilot_but_email_always_asks():
    assert decide(Autonomy.COPILOT, Risk.PERSONAL) == Decision.ALLOW
    assert decide(Autonomy.ASSIST, Risk.PERSONAL) == Decision.DENY
    assert decide(Autonomy.AUTONOMOUS, Risk.EXTERNAL) == Decision.ASK


def test_times_are_local_unless_an_offset_is_given():
    local = dt.datetime(2026, 11, 26, 15, 0).astimezone().timestamp()
    assert parse_when("2026-11-26T15:00") == local
    assert parse_when("2026-11-26 15:00") == local
    assert parse_when("2026-11-26T19:00Z") == dt.datetime(2026, 11, 26, 19, tzinfo=dt.timezone.utc).timestamp()
    assert parse_when("") is None
    with pytest.raises(ToolError):
        parse_when("tomorrow-ish")


def test_ics_feed_parsing():
    events = parse_ics(_ics_for_today())
    assert [e["title"] for e in events] == ["Dentist, Dr. Ali", "Gym with a very long title that is folded onto two lines"]
    assert events[0]["location"] == "Port of Spain" and events[0]["ends_at"] - events[0]["starts_at"] == 3600
    assert events[1]["recurring"] is True and events[0]["recurring"] is False


def test_todos_reminders_and_memory(settings):
    from atlas_core.db import Database

    p = Personal(Database(settings.db_path), settings)
    soon = (dt.datetime.now() + dt.timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%S")
    later = (dt.datetime.now() + dt.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    a = p.add_todo("Call mum", soon)
    p.add_todo("Buy cocoa", later)
    assert [t["text"] for t in p.todos()] == ["Call mum", "Buy cocoa"]
    due = p.due_reminders()
    assert [d["text"] for d in due] == ["Call mum"]
    assert p.due_reminders() == []  # each reminder fires once
    p.complete_todo("cocoa")
    assert [t["text"] for t in p.todos()] == ["Call mum"] and len(p.todos(True)) == 2
    with pytest.raises(ToolError):
        p.complete_todo("nothing like this")
    p.delete_todo(a["id"])

    p.remember("Prefers tea over coffee, no sugar", "preference")
    p.remember("Sister Kiana lives in Arima", "person")
    n = p.remember("Carnival costume deposit is due on 2 January, band is Tribe", "note", "Carnival plan")
    hits = p.recall("when is the carnival deposit")
    assert hits[0]["id"] == n["id"]
    assert p.recall("kiana")[0]["kind"] == "person"
    brief = p.brief()
    assert "tea over coffee" in brief and "Carnival" not in brief  # notes are searched, not injected
    assert p.forget(n["id"]) and p.recall("carnival") == []


def test_email_addresses_and_summaries():
    assert clean_addresses(["Ann <ann@example.com>", "bob@example.org, cy@example.net"]) == ["ann@example.com", "bob@example.org", "cy@example.net"]
    with pytest.raises(ToolError):
        clean_addresses(["not an address"])
    with pytest.raises(ToolError):
        clean_addresses([])
    raw = (b"From: Ann <ann@example.com>\r\nSubject: Lunch?\r\nDate: Tue, 24 Nov 2026 12:00:00 -0400\r\n"
           b"Message-ID: <m1@example.com>\r\nContent-Type: text/html\r\n\r\n<p>Free <b>Thursday</b>?</p><script>x()</script>")
    s = _summarise(email.message_from_bytes(raw, policy=email.policy.default))
    assert s["subject"] == "Lunch?" and s["snippet"] == "Free Thursday ?" and s["message_id"] == "<m1@example.com>"


async def test_send_email_goes_through_approval_and_smtp(make_engine, scripted, settings, monkeypatch):
    settings.email_address, settings.email_app_password = "me@gmail.com", "abcdabcdabcdabcd"
    eng = make_engine()
    assert eng.personal.mail_hosts() == ("imap.gmail.com", "smtp.gmail.com", 465)
    sent = []
    monkeypatch.setattr(eng.personal, "_send_mail", lambda msg: sent.append(msg))
    scripted.push(reply("", [("email_send", {"to": ["ann@example.com"], "subject": "Thursday", "body": "Yes, lunch at 1."})]),
                  reply("Sent it."))
    rid = eng.submit("tell Ann yes to lunch", mode="fast", autonomy="autonomous")
    run = await eng.wait(rid)
    assert run["status"] == "awaiting_approval" and sent == []
    [appr] = eng.db.list_approvals("pending")
    assert appr["tool"] == "email_send" and appr["risk"] == "external"
    eng.decide_approval(appr["id"], True)
    run = await eng.wait(rid)
    assert run["status"] == "completed"
    assert sent[0]["To"] == "ann@example.com" and "me@gmail.com" in str(sent[0]["From"]) and "lunch at 1" in sent[0].get_content()


async def test_todo_tool_runs_without_asking_and_memory_reaches_the_prompt(make_engine, scripted):
    eng = make_engine()
    scripted.push(reply("", [("todo_add", {"text": "Renew passport", "due": "2026-12-01T09:00"}),
                             ("remember", {"text": "Works night shifts on weekends", "kind": "fact"})]),
                  reply("Done, and noted."))
    run = await eng.wait(eng.submit("remind me to renew my passport on 1 Dec at 9; I work nights on weekends", mode="fast"))
    assert run["status"] == "completed"
    assert [t["text"] for t in eng.personal.todos()] == ["Renew passport"]
    scripted.push(reply("Hello."))
    await eng.wait(eng.submit("hi", mode="fast"))
    system = scripted.calls[-1]["messages"][0]["content"]
    assert "Works night shifts on weekends" in system and "good listener" in system


@pytest.fixture
def client(tmp_path, monkeypatch):
    env = tmp_path / "atlas.env"
    env.write_text("GROQ_API_KEY=gsk_one\n")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "GROQ_API_KEY": "gsk_one"})
    with TestClient(create_app(s)) as c:
        yield c, s, env


def test_today_panel_api_with_calendar_feed(client, monkeypatch):
    c, s, env = client
    body = _ics_for_today()

    async def fake_get(self, url, **kw):
        return httpx.Response(200, text=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    assert c.post("/api/calendar/setup", json={"ics_url": "http://insecure.example/cal.ics"}, headers=H).status_code == 422
    assert c.post("/api/calendar/setup", json={"ics_url": "webcal://cal.example/me.ics"}, headers=H).json()["feed_warning"] is None
    start = (dt.datetime.now() + dt.timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M")
    ev = c.post("/api/calendar", json={"title": "Standup", "start": start}, headers=H).json()
    t = c.post("/api/todos", json={"text": "Water plants"}, headers=H).json()
    ag = c.get("/api/agenda").json()
    # Near midnight the events 5 and 30 minutes from now fall on tomorrow, so look at every day they can land on
    days = {(dt.datetime.now() + dt.timedelta(minutes=m)).strftime("%Y-%m-%d") for m in (0, 5, 30)}
    titles = [e["title"] for d in sorted(days) for e in c.get("/api/agenda", params={"day": d}).json()["events"]]
    assert "Standup" in titles and "Dentist, Dr. Ali" in titles and [x["text"] for x in ag["todos"]] == ["Water plants"]
    assert [d["text"] for d in c.get("/api/reminders/due").json()["due"]] == ["Standup"]
    assert c.patch(f"/api/todos/{t['id']}", json={"done": True}, headers=H).json()["done"] == 1
    assert c.delete(f"/api/calendar/{ev['id']}", headers=H).json()["ok"]
    assert "CALENDAR_ICS_URL=webcal://cal.example/me.ics" in env.read_text()


def test_email_setup_and_reset_wipes_the_previous_person(client):
    c, s, env = client
    st = c.get("/api/email/status").json()
    assert st["configured"] is False and "app password" in st["reason"]
    st = c.post("/api/email/setup", json={"address": "me@outlook.com", "app_password": "abcd efgh ijkl mnop"}, headers=H).json()
    assert st["configured"] and st["smtp_host"] == "smtp.office365.com" and st["smtp_port"] == 587
    assert "EMAIL_APP_PASSWORD=abcdefghijklmnop" in env.read_text()
    c.post("/api/memories", json={"text": "Allergic to peanuts", "kind": "fact"}, headers=H)
    c.post("/api/todos", json={"text": "Private thing"}, headers=H)
    assert c.get("/api/memories", params={"q": "peanuts"}).json()[0]["text"] == "Allergic to peanuts"
    c.post("/api/profile/reset", json={"wipe_personal": True}, headers=H)
    assert c.get("/api/memories").json() == [] and c.get("/api/todos").json() == []
    assert c.get("/api/email/status").json()["configured"] is False and "abcdefghijklmnop" not in env.read_text()


def test_listening_pause_and_update_check(client, monkeypatch):
    c, s, env = client
    assert c.get("/api/listening").json() == {"paused": False}
    assert c.post("/api/listening", json={"paused": True}, headers=H).json() == {"paused": True}
    assert c.get("/api/listening").json()["paused"] is True
    up = c.get("/api/update").json()
    assert up["configured"] is False and up["available"] is False and "public download" in up["reason"]
    manifest = {"version": "9.0.0", "url": "https://dl.example/Atlas-Setup-9.0.0.exe", "sha256": "a" * 64, "notes": "New"}

    async def fake_get(self, url, **kw):
        return httpx.Response(200, json=manifest, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    up = c.post("/api/update/url", json={"url": "https://dl.example/latest.json"}, headers=H).json()
    assert up["available"] is True and up["latest"] == "9.0.0" and up["can_install"] is False
    assert c.post("/api/update/install", headers=H).status_code == 400  # only the installed Windows app updates itself


async def test_update_download_checks_the_hash(tmp_path):
    from atlas_core import updates

    payload = b"MZ fake installer"
    import hashlib

    def handler(request):
        return httpx.Response(200, content=payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as cli:
        good = {"version": "9.0.0", "url": "https://dl.example/a.exe", "sha256": hashlib.sha256(payload).hexdigest()}
        out = await updates.download(good, tmp_path, client=cli)
        assert out.read_bytes() == payload
        with pytest.raises(updates.UpdateError):
            await updates.download(good | {"sha256": "0" * 64}, tmp_path / "bad", client=cli)
    assert not any((tmp_path / "bad").iterdir())
    assert updates.newer("0.10.0", "0.5.0") and not updates.newer("0.5.0", "0.5.0")
    with pytest.raises(updates.UpdateError):
        updates.validate_manifest({"version": "1.0", "url": "http://x/a.exe", "sha256": "a" * 64})


def test_reminder_time_window(settings):
    from atlas_core.db import Database

    p = Personal(Database(settings.db_path), settings)
    start = (dt.datetime.now() + dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")
    p.add_event("Later meeting", start)
    assert p.due_reminders() == []
    assert [d["text"] for d in p.due_reminders(now=time.time() + 3 * 3600)] == ["Later meeting"]
