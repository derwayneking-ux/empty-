"""What matters in the inbox, putting an event in the user's own calendar app, and "what did I miss"."""

from __future__ import annotations

import time

import pytest

from atlas_core.phone import PhoneService
from atlas_core.phone.sim import SimPhoneLink
from atlas_core.catchup import CatchUp, build_catchup_tools, log_call
from atlas_core.config import Settings
from atlas_core.contacts import Contacts
from atlas_core.db import Database
from atlas_core.toolpick import groups_for
from atlas_core.tools.personal import Personal, build_personal_tools, ensure_schema, flag_mail, parse_ics

MAIL = [
    {"from": "Shop <news@shop.example>", "subject": "Black Friday deals", "snippet": "Up to 70% off today", "bulk": True},
    {"from": "Ana Lee <ana@example.com>", "subject": "Lunch Friday?", "snippet": "Are we still on?"},
    {"from": "TSTT Billing <billing@tstt.example>", "subject": "Your bill is due tomorrow", "snippet": "Balance due: 450 TTD"},
    {"from": "Bank <alerts@bank.example>", "subject": "Unusual activity", "snippet": "Verify your sign-in"},
]


@pytest.fixture
def p(tmp_path):
    db = Database(tmp_path / "a.db")
    ensure_schema(db)
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws"),
                           "EMAIL_ADDRESS": "me@gmail.com", "EMAIL_APP_PASSWORD": "abcdabcdabcdabcd"})
    return Personal(db, s)


def test_flags_say_what_matters_and_why():
    news, ana, bill, bank = (flag_mail(m, {"ana@example.com"}) for m in MAIL)
    assert not news["matters"] and "newsletter" in " ".join(news["reasons"])
    assert ana["matters"] and "contacts" in ana["reasons"][0]
    assert bill["matters"] and "about money" in bill["reasons"]
    assert "could be a scam" in " ".join(bank["reasons"])


@pytest.mark.asyncio
async def test_important_only_reads_contacts_and_sorts(p, monkeypatch):
    Contacts(p.db).save("Ana", email="ana@example.com")

    async def fake_read(self, folder="INBOX", limit=10, unread_only=False, search=""):
        return [dict(m, date=time.time(), message_id="") for m in MAIL]

    monkeypatch.setattr(Personal, "read_mail", fake_read)
    out = await build_personal_tools(p)["email_read"].run({"important_only": True})
    assert out.ok and out.output.startswith("3 of 4 emails look like they matter")
    assert [m["subject"] for m in out.data["emails"]][0] == "Your bill is due tomorrow"
    assert "Black Friday" not in out.output and out.data["untrusted"]


@pytest.mark.asyncio
async def test_event_goes_to_my_calendar_app_as_ics(p, tmp_path, monkeypatch):
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    out = await build_personal_tools(p)["calendar_to_my_app"].run(
        {"title": "Dentist, Dr. Ali", "start": "2026-12-01T09:30", "location": "Port of Spain", "open": False})
    assert out.ok and out.data["path"].endswith(".ics") and out.data["verified"] is False
    ics = open(out.data["path"], encoding="utf-8", newline="").read()
    assert "\r\n" in ics and "SUMMARY:Dentist\\, Dr. Ali" in ics
    ev = parse_ics(ics)[0]
    assert ev["title"] == "Dentist, Dr. Ali" and ev["ends_at"] - ev["starts_at"] == 3600
    assert "calendar" in groups_for("put the dentist on my outlook calendar")


def test_missed_calls_are_kept(p):
    sim = SimPhoneLink()

    def kept(state, call):
        if call["direction"] == "in" and state == "stopped_ringing":
            log_call(p.db, {"caller": call["name"], "at": call["events"][0]["at"], "outcome": "missed or answered on the phone"})

    svc = PhoneService(sim, Contacts(p.db), p.s, on_event=kept)
    sim.ring("Mom")
    svc.tick()
    sim.stop_ringing()
    svc.tick()
    assert p.db.get_kv("call_log")[0]["caller"] == "Mom"


@pytest.mark.asyncio
async def test_what_did_i_miss(p, monkeypatch):
    async def fake_read(self, folder="INBOX", limit=10, unread_only=False, search=""):
        return [dict(m, date=time.time(), message_id="") for m in MAIL]

    monkeypatch.setattr(Personal, "read_mail", fake_read)
    log_call(p.db, {"caller": "Mom", "at": time.time() - 600, "outcome": "missed or answered on the phone"})
    log_call(p.db, {"caller": "Old", "at": time.time() - 30 * 3600, "outcome": "declined"})
    p.add_todo("Call the bank", "2020-01-01T09:00")
    p.db.execute("UPDATE todos SET due_at=?", (time.time() - 300,))
    tool = build_catchup_tools(CatchUp(p.db, p))["what_did_i_miss"]
    out = await tool.run({})
    assert "Mom" in out.output and "Old" not in out.output
    assert "Your bill is due tomorrow" in out.output and "Black Friday" not in out.output
    assert "Call the bank" in out.output and out.data["calls"] == 1
    again = await tool.run({})
    assert again.data["calls"] == 0 and "none seen" in again.output  # counted from the last catch-up
    assert "daily" in groups_for("what did I miss?")
