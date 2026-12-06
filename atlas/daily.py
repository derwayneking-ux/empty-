"""Calendar, email and phone calls.

- Calendar: Atlas keeps its own events (like reminders, adding one does not ask). It reads and writes standard
  iCalendar (.ics) files, so events can come from and go to Outlook, Google Calendar or Apple Calendar.
- Email: sent through the mail server you set up (your provider's SMTP settings and an app password). Every message
  asks first and shows who it goes to and what it says. A copy is kept in Atlas's folder under Sent.
- Calls: Atlas finds the number and hands a tel: link to the calling app Windows has for it (Phone Link with your
  phone, Teams, Skype). Every call asks first. Atlas itself cannot hear or speak on the call.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import smtplib
import ssl
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Any, Callable

from . import builtin
from .config import Settings, write_private
from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

# --------------------------------------------------------------------------- calendar


class Calendar:
    def __init__(self, path: Path):
        self.path = path

    def all(self) -> list[dict[str, Any]]:
        try:
            items = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return sorted((e for e in items if isinstance(e, dict)), key=lambda e: e["start"])

    def _save(self, items: list[dict[str, Any]]) -> None:
        write_private(self.path, json.dumps(items, indent=1))

    def add(self, title: str, start: datetime, minutes: float = 60, location: str = "", note: str = "",
            uid: str = "", all_day: bool = False) -> dict[str, Any]:
        title = " ".join(title.split())[:200]
        if not title:
            raise ToolError("What is the event called?")
        minutes = max(1.0, min(float(minutes or 60), 60 * 24 * 14))
        end = start + timedelta(minutes=minutes)
        e = {"id": uuid.uuid4().hex[:8], "uid": uid or f"{uuid.uuid4()}@atlas", "title": title,
             "start": start.isoformat(timespec="minutes"), "end": end.isoformat(timespec="minutes"),
             "all_day": all_day, "location": location.strip()[:200], "note": note.strip()[:1000]}
        self._save(self.all() + [e])
        return e

    def remove(self, eid: str) -> bool:
        items = self.all()
        kept = [e for e in items if e["id"] != eid]
        self._save(kept)
        return len(kept) != len(items)

    def between(self, a: datetime, b: datetime) -> list[dict[str, Any]]:
        return [e for e in self.all() if datetime.fromisoformat(e["end"]) > a and datetime.fromisoformat(e["start"]) < b]

    def upcoming(self, days: float = 7, now: datetime | None = None) -> list[dict[str, Any]]:
        now = now or datetime.now()
        return self.between(now, now + timedelta(days=days))


def when_text(e: dict[str, Any]) -> str:
    s = datetime.fromisoformat(e["start"])
    if e.get("all_day"):
        return f"{s:%a %d %b} (all day)"
    return f"{s:%a %d %b %H:%M}–{datetime.fromisoformat(e['end']):%H:%M}"


# iCalendar (RFC 5545) -------------------------------------------------------------------------------------------


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def _unesc(text: str) -> str:
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), text)


def _fold(line: str) -> str:
    out, cur = [], ""
    for ch in line:
        if len((cur + ch).encode("utf-8")) > 75:
            out.append(cur)
            cur = " " + ch
        else:
            cur += ch
    return "\r\n".join(out + [cur])


def to_ics(events: list[dict[str, Any]]) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Atlas//Atlas assistant//EN", "CALSCALE:GREGORIAN"]
    for e in events:
        s, t = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])
        lines += ["BEGIN:VEVENT", f"UID:{e['uid']}", f"DTSTAMP:{stamp}"]
        if e.get("all_day"):
            lines += [f"DTSTART;VALUE=DATE:{s:%Y%m%d}", f"DTEND;VALUE=DATE:{t:%Y%m%d}"]
        else:  # floating local time: the time you see is the time it happens, wherever the file is opened
            lines += [f"DTSTART:{s:%Y%m%dT%H%M%S}", f"DTEND:{t:%Y%m%dT%H%M%S}"]
        lines.append(f"SUMMARY:{_esc(e['title'])}")
        if e.get("location"):
            lines.append(f"LOCATION:{_esc(e['location'])}")
        if e.get("note"):
            lines.append(f"DESCRIPTION:{_esc(e['note'])}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def _ics_time(value: str, params: str) -> tuple[datetime, bool]:
    if "VALUE=DATE" in params.upper() or re.fullmatch(r"\d{8}", value):
        d = datetime.strptime(value[:8], "%Y%m%d")
        return d, True
    if value.endswith("Z"):  # UTC: shown in this computer's local time
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None), False
    return datetime.strptime(value[:15], "%Y%m%dT%H%M%S"), False  # local, or TZID (taken as local time)


def parse_ics(text: str) -> list[dict[str, Any]]:
    unfolded = re.sub(r"\r?\n[ \t]", "", text)
    events, cur = [], None
    for raw in unfolded.splitlines():
        if raw == "BEGIN:VEVENT":
            cur = {}
            continue
        if raw == "END:VEVENT":
            if cur and "DTSTART" in cur and cur.get("SUMMARY"):
                start, all_day = _ics_time(*cur["DTSTART"])
                if "DTEND" in cur:
                    end = _ics_time(*cur["DTEND"])[0]
                elif "DURATION" in cur:
                    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:\d+S)?", cur["DURATION"][0])
                    d, h, mi = (int(x or 0) for x in m.groups()) if m else (0, 1, 0)
                    end = start + timedelta(days=d, hours=h, minutes=mi)
                else:
                    end = start + (timedelta(days=1) if all_day else timedelta(hours=1))
                events.append({"uid": cur.get("UID", ("", ""))[0], "title": _unesc(cur["SUMMARY"][0]), "start": start,
                               "minutes": max(1, (end - start).total_seconds() / 60), "all_day": all_day,
                               "location": _unesc(cur.get("LOCATION", ("", ""))[0]),
                               "note": _unesc(cur.get("DESCRIPTION", ("", ""))[0])})
            cur = None
            continue
        if cur is None or ":" not in raw:
            continue
        head, value = raw.split(":", 1)
        name, _, params = head.partition(";")
        cur[name.upper()] = (value, params)
    return events


def import_ics(cal: Calendar, text: str) -> tuple[int, int]:
    have = {e["uid"] for e in cal.all()}
    added = skipped = 0
    for ev in parse_ics(text):
        if ev["uid"] and ev["uid"] in have:
            skipped += 1
            continue
        cal.add(ev["title"], ev["start"], ev["minutes"], ev["location"], ev["note"], uid=ev["uid"], all_day=ev["all_day"])
        have.add(ev["uid"])
        added += 1
    return added, skipped


# --------------------------------------------------------------------------- email

_ADDR = re.compile(r"[^@\s,;<>\"]{1,64}@[^@\s,;<>\"]{1,190}\.[A-Za-z]{2,24}")
MAX_RECIPIENTS = 20


def recipients(to: str) -> list[str]:
    found = [x.strip() for x in re.split(r"[,;\s]+", to or "") if x.strip()]
    bad = [x for x in found if not _ADDR.fullmatch(x)]
    if bad:
        raise ToolError(f"These are not email addresses: {', '.join(bad[:5])}")
    if not found:
        raise ToolError("Who should the email go to? Give an email address (contact_find can look one up).")
    if len(found) > MAX_RECIPIENTS:
        raise ToolError(f"Atlas sends to at most {MAX_RECIPIENTS} people at once.")
    return list(dict.fromkeys(found))


def mail_ready(s: Settings) -> dict[str, Any]:
    m = s.mail or {}
    if not (m.get("host") and m.get("from_addr")):
        raise ToolError("Email is not set up yet. In Settings → Email, enter your provider's outgoing (SMTP) server and "
                        "an app password.")
    return m


def send_email(s: Settings, to: str, subject: str, body: str, timeout: float = 30) -> dict[str, Any]:
    m = mail_ready(s)
    rcpt = recipients(to)
    if not body.strip():
        raise ToolError("The email needs a message.")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = m["from_addr"], ", ".join(rcpt), " ".join(subject.split())[:300]
    msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid(domain=m["from_addr"].split("@")[-1])
    msg.set_content(body)
    host, port, security = m["host"], int(m.get("port") or 587), m.get("security") or "starttls"
    ctx = ssl.create_default_context()
    try:
        if security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=timeout, context=ctx)
        else:
            server = smtplib.SMTP(host, port, timeout=timeout)
        with server:
            if security == "starttls":
                server.starttls(context=ctx)
            if m.get("user"):
                server.login(m["user"], s.mail_password)
            refused = server.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        raise ToolError("The mail server did not accept the user name or password. Use an app password if your "
                        "provider has two-step sign-in.") from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise ToolError(f"The email was not sent: {type(exc).__name__}: {str(exc)[:200]}") from exc
    sent_to = [r for r in rcpt if r not in (refused or {})]
    safe = re.sub(r"[^\w -]", "", msg["Subject"])[:50]
    copy = builtin.inside(f"Sent/{time.strftime('%Y-%m-%d %H%M%S')} {safe}.eml")
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_bytes(bytes(msg))
    return {"to": sent_to, "refused": sorted(refused or {}), "copy": copy.relative_to(builtin.workspace()).as_posix()}


# --------------------------------------------------------------------------- calls

_NUMBER = re.compile(r"\+?[\d\s().-]{3,25}")


def tel_uri(number: str) -> str:
    number = number.strip()
    if not _NUMBER.fullmatch(number) or sum(c.isdigit() for c in number) < 3:
        raise ToolError("That is not a phone number.")
    return "tel:" + ("+" if number.startswith("+") else "") + re.sub(r"\D", "", number)


def start_call(number: str, opener: Callable[[str], None] | None = None) -> str:
    uri = tel_uri(number)
    if opener is None:
        if sys.platform != "win32":
            raise ToolError("Starting calls works on Windows (with Phone Link, Teams or Skype).")
        opener = os.startfile  # type: ignore[attr-defined]
    try:
        opener(uri)
    except OSError as exc:
        raise ToolError("Windows has no app for calls. Open Phone Link and pair your phone (or install Teams or "
                        "Skype), then try again.") from exc
    return uri


# --------------------------------------------------------------------------- tools


def build_daily_tools(cal: Calendar, settings: Callable[[], Settings], contacts: Any) -> dict[str, Tool]:
    from .productivity import parse_when

    s = {"type": "string"}

    async def ev_add(a):
        said = str(a.get("when", ""))
        start = parse_when(said, daytime=True)
        guessed = start != parse_when(said)
        try:
            minutes = float(a.get("minutes") or 60)
        except (TypeError, ValueError):
            minutes = 60
        e = cal.add(str(a.get("title", "")), start, minutes, str(a.get("location") or ""), str(a.get("note") or ""))
        return ToolResult(True, f"Added '{e['title']}' on {when_text(e)} (id {e['id']})."
                          + (f" ('{said}' was read as the afternoon; say 'am' for the night.)" if guessed else ""))

    async def ev_list(a):
        evs = cal.upcoming(float(a.get("days") or 7))
        text = "\n".join(f"- [{e['id']}] {when_text(e)}: {e['title']}" + (f" at {e['location']}" if e["location"] else "")
                         for e in evs) or "Nothing on the calendar in that time."
        return ToolResult(True, wrap_untrusted("calendar", text).render())

    async def ev_remove(a):
        return ToolResult(True, "Removed." if cal.remove(str(a.get("id", ""))) else "No event with that id.")

    async def ev_export(a):
        p = builtin.inside(str(a.get("path") or "Calendar/atlas.ics"))
        if p.suffix.lower() != ".ics":
            p = p.with_suffix(".ics")
        p.parent.mkdir(parents=True, exist_ok=True)
        builtin.before_write(p)
        p.write_bytes(to_ics(cal.all()).encode("utf-8"))
        return ToolResult(True, f"Saved {len(cal.all())} events as {p.relative_to(builtin.workspace()).as_posix()}. "
                          "Open it, or import it in Outlook or Google Calendar.")

    async def ev_import(a):
        p = builtin.inside(str(a.get("path", "")))
        if not p.is_file():
            raise ToolError("That file does not exist in Atlas's folder.")
        added, skipped = import_ics(cal, p.read_text(encoding="utf-8", errors="replace"))
        return ToolResult(True, f"Imported {added} events" + (f"; {skipped} were already in the calendar." if skipped else "."))

    async def mail(a):
        r = await asyncio.to_thread(send_email, settings(), str(a.get("to", "")), str(a.get("subject", "")),
                                    str(a.get("body", "")))
        return ToolResult(True, f"Sent to {', '.join(r['to'])}." + (f" Refused by the server: {', '.join(r['refused'])}."
                                                                    if r["refused"] else "") + f" A copy is in {r['copy']}.")

    async def call(a):
        number = str(a.get("number") or "").strip()
        who = str(a.get("contact") or "").strip()
        if not number and who:
            found = [c for c in contacts.find(who) if c.get("phone")]
            if not found:
                raise ToolError(f"No contact matching '{who}' has a phone number.")
            if len(found) > 1:
                raise ToolError("Several contacts match: " + ", ".join(f"{c['name']} ({c['phone']})" for c in found[:5])
                                + ". Say which one.")
            number = found[0]["phone"]
        uri = await asyncio.to_thread(start_call, number)
        return ToolResult(True, f"Started the call ({uri}) in your calling app. Atlas cannot hear or speak on it.")

    def call_risk(a):
        return Risk.EXTERNAL

    return {
        "calendar_add": Tool("calendar_add", "Add an event to the user's Atlas calendar. 'when' is like 'tomorrow at 9:00', "
                             "'in 2 hours' or 2026-12-06T09:00; minutes is the length.",
                             _obj({"title": s, "when": s, "minutes": {"type": "number"}, "location": s, "note": s},
                                  ["title", "when"]), lambda a: Risk.PERSONAL, ev_add),
        "calendar_list": Tool("calendar_list", "List calendar events in the next few days.",
                              _obj({"days": {"type": "number"}}, []), lambda a: Risk.READ, ev_list),
        "calendar_remove": Tool("calendar_remove", "Remove a calendar event by its id.", _obj({"id": s}, ["id"]),
                                lambda a: Risk.PERSONAL, ev_remove),
        "calendar_export": Tool("calendar_export", "Save the calendar as an .ics file (for Outlook, Google or Apple "
                                "Calendar).", _obj({"path": s}, []), lambda a: Risk.WRITE, ev_export),
        "calendar_import": Tool("calendar_import", "Add the events from an .ics file in Atlas's folder (exported from "
                                "Outlook, Google or Apple Calendar).", _obj({"path": s}, ["path"]),
                                lambda a: Risk.PERSONAL, ev_import),
        "email_send": Tool("email_send", "Send an email through the user's mail account. The user sees and approves "
                           "every message.", _obj({"to": s, "subject": s, "body": s}, ["to", "subject", "body"]),
                           lambda a: Risk.EXTERNAL, mail),
        "call_start": Tool("call_start", "Start a phone call to a number or a saved contact, in the user's calling app "
                           "(Phone Link). The user approves every call.", _obj({"number": s, "contact": s}, []),
                           call_risk, call),
    }


def today_text(cal: Calendar, now: datetime | None = None) -> str:
    """The calendar for the briefing: anything still to come today and in the next 24 hours (asked late in the
    evening, tomorrow morning matters more than what is already over)."""
    now = now or datetime.now()
    start = datetime.combine(now.date(), datetime.min.time())
    evs = [e for e in cal.between(start, now + timedelta(hours=24)) if datetime.fromisoformat(e["end"]) > now]
    return ("Calendar, next 24 hours: " + "; ".join(f"{when_text(e)} {e['title']}" for e in evs)) if evs \
        else "Nothing on the calendar in the next 24 hours."

