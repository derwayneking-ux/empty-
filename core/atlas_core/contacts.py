"""The person's own phone book, so "call Mom" works. Kept locally in Atlas's database, never uploaded."""

from __future__ import annotations

import re
import secrets
import time
from typing import Any

from .db import Database
from .phone.numbers import NumberError, normalise, pretty, same
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

EMAIL = re.compile(r"[^@\s,;]+@[^@\s,;]+\.[A-Za-z]{2,}")
RELATION_WORDS = re.compile(r"^(?:my|the)\s+", re.I)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", RELATION_WORDS.sub("", (name or "").strip().lower())).strip()


class Contacts:
    def __init__(self, db: Database, settings: Any = None):
        self.db = db
        self.s = settings
        db.execute("""CREATE TABLE IF NOT EXISTS contacts (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, number TEXT NOT NULL, aliases TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL)""")
        cols = {r["name"] for r in db.query("PRAGMA table_info(contacts)")}
        if "email" not in cols:  # added later: "send that to Mom" needs an address
            db.execute("ALTER TABLE contacts ADD COLUMN email TEXT NOT NULL DEFAULT ''")
        # Numbers saved before 26 Nov 2026 were kept as typed ("868-555-1234" became "8685551234", which then
        # dialled +868...). Put every number that can be completed into one form now; leave the rest as they are.
        for r in db.query("SELECT id, number FROM contacts"):
            if r["number"] and not r["number"].startswith("+"):
                try:
                    db.execute("UPDATE contacts SET number=? WHERE id=?", (self.number(r["number"]), r["id"]))
                except ToolError:
                    pass

    def number(self, raw: str) -> str:
        """The number in E.164 (+18685551234), completed with the country from settings (Trinidad and Tobago by default)."""
        try:
            return normalise(raw, getattr(self.s, "country", "") or "TT", getattr(self.s, "call_country_code", "") or "")
        except NumberError as exc:
            raise ToolError(str(exc)) from exc

    def all(self) -> list[dict[str, Any]]:
        return self.db.query("SELECT id, name, number, aliases, notes, email FROM contacts ORDER BY name COLLATE NOCASE")

    def save(self, name: str, number: str = "", aliases: str = "", notes: str = "", email: str = "") -> dict[str, Any]:
        """Add a contact, or update the one with this name. A number saved under another name is refused,
        so "Mom", "Mum" and "Mother" don't become three entries for one phone."""
        name = (name or "").strip()[:80]
        email = (email or "").strip()[:120]
        if email and not EMAIL.fullmatch(email):
            raise ToolError(f"{email!r} is not an email address.")
        e164 = self.number(number) if (number or "").strip() else ""
        existing = self.find(name, exact=True)
        if e164:
            owner = next((r for r in self.all() if r["number"] and same(r["number"], e164) and (not existing or r["id"] != existing["id"])), None)
            if owner:
                raise ToolError(f"{pretty(e164)} is already saved as {owner['name']}. To call them {name!r} too, add "
                                f"{name!r} as another name for {owner['name']} (aliases).")
        if existing:
            row = {**existing, "number": e164 or existing["number"], "aliases": aliases or existing["aliases"],
                   "notes": notes or existing["notes"], "email": email or existing.get("email", "")}
            self.db.execute("UPDATE contacts SET number=?, aliases=?, notes=?, email=? WHERE id=?",
                            (row["number"], row["aliases"], row["notes"], row["email"], existing["id"]))
            return {**row, "updated": True}
        if not name or (not e164 and not email):
            raise ToolError("A contact needs a name and a phone number (or an email address).")
        clash = self.find(name)
        if clash and _key(name) in [_key(a) for a in (clash["aliases"] or "").split(",")]:
            raise ToolError(f"{name!r} is already another name for {clash['name']}.")
        cid = f"ct_{secrets.token_hex(5)}"
        self.db.execute("INSERT INTO contacts(id,name,number,aliases,notes,email,created_at) VALUES(?,?,?,?,?,?,?)",
                        (cid, name, e164, (aliases or "")[:200], (notes or "")[:300], email, time.time()))
        return {"id": cid, "name": name, "number": e164, "aliases": aliases or "", "notes": notes or "", "email": email, "updated": False}

    def match(self, name: str) -> dict[str, Any]:
        """Who "name" means: exact (name or alias), unique (one partial match), ambiguous (several) or none.
        A number finds the contact with that number."""
        q = (name or "").strip()
        rows = self.all()
        if re.fullmatch(r"\+?[\d\s().-]{7,20}", q):
            hit = [r for r in rows if r["number"] and same(r["number"], q)]
            return {"status": "exact" if hit else "none", "contact": hit[0] if hit else None, "candidates": hit}
        k = _key(q)
        if not k:
            return {"status": "none", "contact": None, "candidates": []}
        exact = [r for r in rows if k in [_key(r["name"]), *(_key(a) for a in (r["aliases"] or "").split(","))]]
        if exact:
            return {"status": "exact", "contact": exact[0], "candidates": exact}
        part = [r for r in rows if k in _key(r["name"]) or _key(r["name"]).split(" ")[0] == k]
        if len(part) == 1:
            return {"status": "unique", "contact": part[0], "candidates": part}
        return {"status": "ambiguous" if part else "none", "contact": None, "candidates": part}

    def search(self, q: str) -> list[dict[str, Any]]:
        k = _key(q)
        digits = re.sub(r"\D", "", q or "")
        return [r for r in self.all() if (k and (k in _key(r["name"]) or k in _key(r["aliases"] or "")))
                or (len(digits) >= 3 and digits in re.sub(r"\D", "", r["number"] or ""))]

    def find(self, name: str, exact: bool = False) -> dict[str, Any] | None:
        m = self.match(name)
        if m["status"] == "exact" or (m["status"] == "unique" and not exact):
            return m["contact"]
        return None

    def delete(self, cid: str) -> bool:
        return self.db.execute("DELETE FROM contacts WHERE id=?", (cid,)).rowcount > 0


def _line(r: dict[str, Any]) -> str:
    parts = [pretty(r["number"])] if r.get("number") else []
    if r.get("email"):
        parts.append(f"email {r['email']}")
    return ", ".join(parts) or "no number or email"


def build_contact_tools(c: Contacts) -> dict[str, Tool]:
    async def save(a: dict[str, Any]) -> ToolResult:
        r = c.save(a["name"], a.get("number", ""), a.get("aliases", ""), a.get("notes", ""), a.get("email", ""))
        return ToolResult(True, f"Saved {r['name']}: {_line(r)}.", {"contact": r})

    async def find(a: dict[str, Any]) -> ToolResult:
        q = a.get("name", "")
        if q:
            m = c.match(q)
            if m["status"] == "ambiguous":
                return ToolResult(False, f"Several contacts match {q!r}: " + "; ".join(f"{r['name']}: {_line(r)}" for r in m["candidates"][:6])
                                  + ". Ask which one.", {"candidates": m["candidates"]})
            r = m["contact"]
            return ToolResult(bool(r), f"{r['name']}: {_line(r)}" if r else f"No contact called {q!r}.", {"contact": r})
        rows = c.all()
        return ToolResult(True, "\n".join(f"- {r['name']}: {_line(r)}" for r in rows) or "No contacts saved yet.", {"count": len(rows)})

    async def call(a: dict[str, Any]) -> ToolResult:
        """Put the call card on screen. It never dials: the person checks the number and presses Call."""
        who = str(a.get("who", "")).strip()
        purpose = str(a.get("purpose", "")).strip()[:200]
        if not who:
            raise ToolError("Say who to call: a contact's name or a phone number.")
        digits = sum(ch.isdigit() for ch in who)
        if digits >= 7:
            number = c.number(who)
            card = {"number": number, "contact": "", "purpose": purpose}
            shown = number
        else:
            m = c.match(who)
            if m["status"] == "ambiguous":
                return ToolResult(False, f"Several contacts match {who!r}: " + "; ".join(f"{r['name']}: {_line(r)}" for r in m["candidates"][:6])
                                  + ". Ask which one.", {"candidates": m["candidates"]})
            r = m["contact"]
            if not r or not r.get("number"):
                return ToolResult(False, f"No number saved for {who!r}. Ask for the number, or save it with contact_save first.",
                                  {"call_card": {"number": "", "contact": who, "purpose": purpose}})
            card = {"number": r["number"], "contact": r["name"], "purpose": purpose}
            shown = f"{r['name']} ({r['number']})"
        return ToolResult(True, f"The call card for {shown} is on screen. The person checks it and presses Call; it is not dialled yet, "
                                "and you can't speak on the call. Tell them that in one short sentence.", {"call_card": card})

    s = {"type": "string"}
    return {
        "phone_call": Tool("phone_call", "Start a phone call through Phone Link: puts the call card on screen with the number for the person "
                           "to check and press Call. Use it whenever they ask to call, ring or phone someone; never say you can't make calls.",
                           _obj({"who": {"type": "string", "description": "contact name or phone number"}, "purpose": s}, ["who"]),
                           lambda a: Risk.READ, call, "personal"),
        "contact_save": Tool("contact_save", "Save or update a person in the phone book, e.g. Mom +1 868 555 1234, mom@example.com (aliases: comma-separated other names). A number already saved under another name is refused: add the new name as an alias of that contact instead.",
                             _obj({"name": s, "number": s, "email": s, "aliases": s, "notes": s}, ["name"]), lambda a: Risk.PERSONAL, save, "personal"),
        "contact_find": Tool("contact_find", "Look up a contact's number and email by name, or list all contacts when no name is given. For 'send that to Mom', look Mom up here, then draft the email with the earlier answer as its text.",
                             _obj({"name": s}, []), lambda a: Risk.READ, find, "personal"),
    }
