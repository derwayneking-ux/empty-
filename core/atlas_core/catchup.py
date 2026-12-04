""""What did I miss?": one look at everything that happened while the user was away.

Calls Phone Link saw ring, emails that look like they matter, reminders that went off, tasks that finished,
actions waiting for approval and birthdays coming up. Each part says plainly when it couldn't be checked."""

from __future__ import annotations

import time
from typing import Any, Callable

from .db import Database
from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj
from .tools.personal import Personal, fmt_when

CALL_LOG = "call_log"


def log_call(db: Database, entry: dict[str, Any]) -> None:
    """Keep a call Phone Link reported once its outcome is known (the last 50)."""
    log = db.get_kv(CALL_LOG, []) or []
    db.set_kv(CALL_LOG, [*log, {k: entry.get(k) for k in ("caller", "at", "outcome")}][-50:])


class CatchUp:
    def __init__(self, db: Database, personal: Personal, life: Any = None, clock: Callable[[], float] = time.time):
        self.db, self.p, self.life, self.clock = db, personal, life, clock

    def _table(self, name: str) -> bool:
        return bool(self.db.query("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)))

    async def gather(self, hours: float | None = None) -> dict[str, Any]:
        now = self.clock()
        last = float(self.db.get_kv("catchup_at", 0) or 0)
        since = now - hours * 3600 if hours else (last if last and now - last < 7 * 86400 else now - 12 * 3600)
        calls = [c for c in (self.db.get_kv(CALL_LOG, []) or []) if float(c.get("at") or 0) >= since and c.get("outcome") != "answered on the PC"]
        emails, mail_note = [], None
        ok, why = self.p.email_ready()
        if ok:
            try:
                emails = [m for m in self.p.flag(await self.p.read_mail("INBOX", 25, unread_only=True)) if m["matters"]]
                emails.sort(key=lambda m: -m["score"])
            except ToolError as exc:
                mail_note = str(exc)
        else:
            mail_note = why or "Email is not set up."
        reminders = self.db.query("SELECT text, due_at FROM todos WHERE done=0 AND due_at IS NOT NULL AND due_at >= ? AND due_at <= ? ORDER BY due_at",
                                  (since, now)) if self._table("todos") else []
        runs = self.db.query("SELECT objective, status FROM runs WHERE updated_at >= ? AND status IN ('done','failed','cancelled') ORDER BY updated_at",
                             (since,)) if self._table("runs") else []
        pending = (self.db.query_one("SELECT COUNT(*) AS n FROM approvals WHERE status='pending'") or {"n": 0})["n"] if self._table("approvals") else 0
        birthdays = self.life.birthdays_upcoming(1) if self.life is not None else []
        return {"since": since, "now": now, "calls": calls, "emails": emails, "mail_note": mail_note, "reminders": reminders,
                "runs": runs, "pending_approvals": pending, "birthdays": birthdays}

    def text(self, g: dict[str, Any]) -> tuple[str, bool]:
        parts = [f"Since {fmt_when(g['since'])}:"]
        parts.append("Calls: " + ("; ".join(f"{c['caller']} at {fmt_when(c['at'])} ({c['outcome']})" for c in g["calls"]) or "none seen")
                     + ("" if g["calls"] else " (Atlas only sees calls while Phone Link is open on this PC)"))
        suspicious = False
        if g["mail_note"]:
            parts.append(f"Email: not checked ({g['mail_note']})")
        elif g["emails"]:
            u = wrap_untrusted("email inbox", "\n".join(f"- {m['from']}: {m['subject']} ({'; '.join(m['reasons'])})" for m in g["emails"][:8]))
            suspicious = u.suspicious
            parts.append(f"Emails that look like they matter ({len(g['emails'])}):\n{u.render()}")
        else:
            parts.append("Email: nothing unread looks important")
        parts.append("Reminders that went off: " + ("; ".join(f"{r['text']} ({fmt_when(r['due_at'])})" for r in g["reminders"]) or "none"))
        parts.append("Tasks finished: " + ("; ".join(f"{r['objective'][:80]} ({r['status']})" for r in g["runs"]) or "none"))
        if g["pending_approvals"]:
            parts.append(f"Waiting for your approval: {g['pending_approvals']} (see Approvals)")
        if g["birthdays"]:
            parts.append("Birthdays: " + "; ".join(b.get("name", "") + (" today" if b.get("in_days") == 0 else " tomorrow") for b in g["birthdays"]))
        return "\n".join(parts), suspicious


def build_catchup_tools(c: CatchUp) -> dict[str, Tool]:
    async def missed(a: dict[str, Any]) -> ToolResult:
        hours = float(a.get("hours") or 0) or None
        g = await c.gather(hours)
        text, suspicious = c.text(g)
        c.db.set_kv("catchup_at", g["now"])
        return ToolResult(True, text, {"calls": len(g["calls"]), "emails": len(g["emails"]), "reminders": len(g["reminders"]),
                                       "runs": len(g["runs"]), "pending_approvals": g["pending_approvals"], "untrusted": bool(g["emails"]),
                                       "suspicious": suspicious})

    return {"what_did_i_miss": Tool(
        "what_did_i_miss", "Catch the user up: calls Phone Link saw, emails that matter, reminders that went off, finished tasks, approvals "
        "waiting and birthdays, since they last asked (or the last `hours`).", _obj({"hours": {"type": "number"}}, []),
        lambda a: Risk.READ, missed, "daily")}
