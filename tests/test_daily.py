import asyncio
import shutil
import ssl
import subprocess
from datetime import datetime, timedelta

import pytest

from atlas import daily
from atlas.config import Settings
from atlas.knowledge import Contacts
from atlas.security import Risk, needs_approval
from atlas.tools import ToolError


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "ws"


# ------------------------------------------------------------------ calendar


def test_calendar_add_list_remove(tmp_path):
    cal = daily.Calendar(tmp_path / "c.json")
    now = datetime(2026, 12, 7, 8, 0)
    a = cal.add("Dentist", now.replace(hour=10), 45, "High St")
    cal.add("Lunch with Sam", now.replace(hour=13))
    cal.add("Next month", now + timedelta(days=40))
    assert [e["title"] for e in cal.upcoming(7, now)] == ["Dentist", "Lunch with Sam"]
    assert daily.when_text(a) == "Mon 07 Dec 10:00–10:45"
    assert "Dentist" in daily.today_text(cal, now) and "Next month" not in daily.today_text(cal, now)
    assert cal.remove(a["id"]) and not cal.remove("nope")
    with pytest.raises(ToolError):
        cal.add("   ", now)


def test_ics_round_trip_escapes_and_folds(tmp_path):
    cal = daily.Calendar(tmp_path / "c.json")
    long_note = "Bring: passport, tickets; charger\nand " + "a very long note " * 10
    cal.add("Trip, part 1; Paris", datetime(2026, 12, 10, 9, 30), 120, "Gare du Nord", long_note)
    cal.add("Holiday", datetime(2026, 12, 24), 60 * 24, all_day=True)
    text = daily.to_ics(cal.all())
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    assert "SUMMARY:Trip\\, part 1\\; Paris" in text and "DTSTART;VALUE=DATE:20261224" in text
    back = daily.parse_ics(text)
    assert back[0]["title"] == "Trip, part 1; Paris" and back[0]["note"] == long_note.strip()
    assert back[0]["start"] == datetime(2026, 12, 10, 9, 30) and back[0]["minutes"] == 120
    assert back[1]["all_day"] and back[1]["start"] == datetime(2026, 12, 24)


GOOGLE_EXPORT = (
    "BEGIN:VCALENDAR\r\nPRODID:-//Google Inc//Google Calendar 70.9054//EN\r\nVERSION:2.0\r\n"
    "BEGIN:VEVENT\r\nDTSTART:20261208T150000Z\r\nDTEND:20261208T160000Z\r\nUID:abc123@google.com\r\n"
    "SUMMARY:Team call\r\nDESCRIPTION:Agenda: budget\\, hiring\\nNotes later\r\nLOCATION:Online\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nDTSTART;TZID=Europe/London:20261209T090000\r\nDURATION:PT30M\r\nUID:def456@google.com\r\n"
    "SUMMARY:Stand-up with a long title that goes on and on and gets fold\r\n ed by the exporter\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261225\r\nUID:ghi789@google.com\r\nSUMMARY:Christmas\r\nEND:VEVENT\r\n"
    "END:VCALENDAR\r\n")


def test_import_from_another_calendar_app(tmp_path):
    cal = daily.Calendar(tmp_path / "c.json")
    assert daily.import_ics(cal, GOOGLE_EXPORT) == (3, 0)
    evs = {e["title"]: e for e in cal.all()}
    team = evs["Team call"]
    utc = datetime(2026, 12, 8, 15, 0).replace(tzinfo=__import__("datetime").timezone.utc).astimezone().replace(tzinfo=None)
    assert datetime.fromisoformat(team["start"]) == utc and team["note"] == "Agenda: budget, hiring\nNotes later"
    stand = evs["Stand-up with a long title that goes on and on and gets folded by the exporter"]
    assert stand["start"] == "2026-12-09T09:00" and stand["end"] == "2026-12-09T09:30"
    assert evs["Christmas"]["all_day"]
    assert daily.import_ics(cal, GOOGLE_EXPORT) == (0, 3)  # importing again adds nothing


# ------------------------------------------------------------------ email, against a real SMTP server


class Inbox:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        self.messages.append(envelope)
        return "250 OK"


def smtp_server(**kw):
    from aiosmtpd.controller import Controller
    from aiosmtpd.smtp import AuthResult

    def auth(server, session, envelope, mechanism, data):
        ok = (data.login, data.password) == (b"ada", b"app-password")
        return AuthResult(success=ok, handled=False)  # handled=False: the server answers 235 or 535 itself

    import socket

    with socket.socket() as sock:  # a free port (the controller cannot use port 0)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    inbox = Inbox()
    c = Controller(inbox, hostname="127.0.0.1", port=port, authenticator=auth, auth_require_tls=False,
                   **kw)
    c.start()
    c.test_port = port
    return c, inbox


def mail_settings(port, security="none", password="app-password"):
    s = Settings()
    s.mail = {"host": "127.0.0.1", "port": port, "security": security, "user": "ada", "from_addr": "ada@example.org"}
    s.mail_password = password
    return s


def test_email_is_really_sent(ws):
    c, inbox = smtp_server()
    try:
        r = daily.send_email(mail_settings(c.test_port), "sam@example.com, kim@example.net",
                             "Plans", "See you at 10.\nAda")
        assert r["to"] == ["sam@example.com", "kim@example.net"] and not r["refused"]
        env = inbox.messages[0]
        assert env.mail_from == "ada@example.org" and env.rcpt_tos == ["sam@example.com", "kim@example.net"]
        body = env.content.decode()
        assert "Subject: Plans" in body and "See you at 10." in body and "Message-ID:" in body
        assert (ws / r["copy"]).read_bytes().count(b"See you at 10.") == 1
        with pytest.raises(ToolError, match="app password"):
            daily.send_email(mail_settings(c.test_port, password="wrong"), "sam@example.com",
                             "x", "y")
    finally:
        c.stop()


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl to make a test certificate")
def test_email_refuses_a_server_whose_certificate_cannot_be_verified(ws, tmp_path):
    key, crt = tmp_path / "k.pem", tmp_path / "c.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(crt),
                    "-days", "1", "-subj", "/CN=127.0.0.1"], check=True, capture_output=True)
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(crt, key)
    c, inbox = smtp_server(tls_context=ctx)
    try:
        with pytest.raises(ToolError, match="(?i)certificate"):
            daily.send_email(mail_settings(c.test_port, "starttls"), "sam@example.com", "x", "y")
        assert inbox.messages == []
    finally:
        c.stop()


def test_email_checks_before_connecting(ws):
    with pytest.raises(ToolError, match="not set up"):
        daily.send_email(Settings(), "sam@example.com", "x", "y")
    s = mail_settings(9)
    for to, msg in [("not-an-address", "not email"), ("", "Who should"), (",".join(f"p{i}@x.com" for i in range(21)), "at most")]:
        with pytest.raises(ToolError, match=msg):
            daily.send_email(s, to, "x", "y")
    with pytest.raises(ToolError, match="needs a message"):
        daily.send_email(s, "sam@example.com", "x", "  ")


def test_mail_password_is_protected_and_never_shown(ws):
    s = mail_settings(25)
    s.save()
    loaded = Settings.load()
    assert loaded.mail_password == "app-password" and loaded.mail["host"] == "127.0.0.1"
    pub = loaded.public()
    assert pub["mail_password_set"] is True and "app-password" not in str(pub)
    assert "app-password" in loaded.secrets()  # so it is removed from logs


# ------------------------------------------------------------------ calls


def test_calls(tmp_path):
    assert daily.tel_uri("+44 20 7946 0958") == "tel:+442079460958" and daily.tel_uri("(555) 010-9999") == "tel:5550109999"
    for bad in ["call me", "12", "+44 20 7946 0958; del *", "javascript:alert(1)"]:
        with pytest.raises(ToolError):
            daily.tel_uri(bad)
    opened = []
    assert daily.start_call("+1 555 0100", opened.append) == "tel:+15550100" and opened == ["tel:+15550100"]

    def no_app(uri):
        raise OSError("No application is associated")
    with pytest.raises(ToolError, match="Phone Link"):
        daily.start_call("+1 555 0100", no_app)


def test_call_a_contact_by_name(tmp_path, monkeypatch):
    con = Contacts(tmp_path / "c.json")
    con.save("Sam Jones", phone="+1 555 0100")
    con.save("Sam Lee", phone="+1 555 0199")
    con.save("Priya")
    opened = []
    monkeypatch.setattr(daily, "start_call", lambda n: (opened.append(n), daily.tel_uri(n))[1])
    tools = daily.build_daily_tools(daily.Calendar(tmp_path / "cal.json"), Settings, con)
    with pytest.raises(ToolError, match="Several contacts"):
        asyncio.run(tools["call_start"].run({"contact": "sam"}))
    r = asyncio.run(tools["call_start"].run({"contact": "sam lee"}))
    assert opened == ["+1 555 0199"] and "tel:+15550199" in r.output
    with pytest.raises(ToolError, match="phone number"):
        asyncio.run(tools["call_start"].run({"contact": "priya"}))


def test_what_asks_first(tmp_path):
    t = daily.build_daily_tools(daily.Calendar(tmp_path / "c.json"), Settings, Contacts(tmp_path / "x.json"))
    assert needs_approval(t["email_send"].risk({})) and needs_approval(t["call_start"].risk({}))
    assert needs_approval(t["calendar_export"].risk({}))
    assert t["calendar_add"].risk({}) is Risk.PERSONAL and t["calendar_list"].risk({}) is Risk.READ


def test_late_evening_briefing_includes_tomorrow_morning(tmp_path):
    cal = daily.Calendar(tmp_path / "c.json")
    now = datetime(2026, 12, 5, 23, 50)
    cal.add("Early meeting", datetime(2026, 12, 6, 8, 30), 30)
    cal.add("Already over", datetime(2026, 12, 5, 9, 0), 30)
    cal.add("Next week", datetime(2026, 12, 12, 9, 0), 30)
    text = daily.today_text(cal, now)
    assert "Early meeting" in text and "Already over" not in text and "Next week" not in text
