"""Everyday life on this computer: shopping lists, birthdays, a money log, habits, study cards, news headlines
and the evening wrap-up. Everything is kept in Atlas's local database; only news feeds are fetched (free RSS).
"""

from __future__ import annotations

import datetime as dt
import re
import secrets
import time
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from ..db import Database
from ..security import Risk
from . import Tool, ToolError, ToolResult, _obj

SCHEMA = """
CREATE TABLE IF NOT EXISTS list_items (
    id TEXT PRIMARY KEY, list TEXT NOT NULL, text TEXT NOT NULL, qty TEXT NOT NULL DEFAULT '', done INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS birthdays (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, month INTEGER NOT NULL, day INTEGER NOT NULL, year INTEGER, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS money (
    id TEXT PRIMARY KEY, amount REAL NOT NULL, currency TEXT NOT NULL, category TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'spent', at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS habit_log (
    habit TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY (habit, day));
CREATE TABLE IF NOT EXISTS study_cards (
    id TEXT PRIMARY KEY, deck TEXT NOT NULL, front TEXT NOT NULL, back TEXT NOT NULL, box INTEGER NOT NULL DEFAULT 0,
    due_at REAL NOT NULL, created_at REAL NOT NULL);
"""

# Free headline feeds; the person can set their own in ATLAS_NEWS_FEEDS (comma-separated RSS links).
DEFAULT_FEEDS = ["https://feeds.bbci.co.uk/news/world/rss.xml", "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"]
BOX_DAYS = [0, 1, 3, 7, 16, 35]  # spaced repetition: a card you know moves to a later box
MONTHS = {m.lower(): i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                               "September", "October", "November", "December"], 1)}


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(4)}"


def _day(ts: float | None = None) -> str:
    return dt.date.fromtimestamp(ts or time.time()).isoformat()


def parse_birthday(raw: str) -> tuple[int, int, int | None]:
    """'March 4', '4 March 1990', '1990-03-04', '03-04' (month-day) -> (month, day, year or None)."""
    t = (raw or "").strip().lower().replace(",", " ")
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif re.fullmatch(r"(\d{1,2})-(\d{1,2})", t):
        mo, d = map(int, t.split("-"))
        y = None
    else:
        words = t.split()
        mo = next((v for k, v in MONTHS.items() for w in words if len(w) >= 3 and k.startswith(w[:3])), None)
        nums = [int(re.sub(r"\D", "", w)) for w in words if re.sub(r"\D", "", w)]
        d = next((n for n in nums if 1 <= n <= 31), None)
        y = next((n for n in nums if n > 1900), None)
        if mo is None or d is None:
            raise ToolError(f"I couldn't read the date {raw!r}. Say it like 'March 4' or '1990-03-04'.")
    try:
        dt.date(y or 2000, mo, d)
    except ValueError as exc:
        raise ToolError(f"{raw!r} isn't a real date.") from exc
    return mo, d, y


def days_until(month: int, day: int, today: dt.date | None = None) -> int:
    today = today or dt.date.today()
    for year in (today.year, today.year + 1):
        try:
            when = dt.date(year, month, day)
        except ValueError:  # 29 February in a normal year: count it on 28 February
            when = dt.date(year, 2, 28)
        if when >= today:
            return (when - today).days
    return 365


def parse_feed(xml: str, limit: int = 5) -> list[dict[str, str]]:
    root = ET.fromstring(xml)
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        if title:
            out.append({"title": title, "link": (item.findtext("link") or "").strip(), "published": (item.findtext("pubDate") or "").strip()})
        if len(out) >= limit:
            break
    return out


class Life:
    def __init__(self, db: Database, feeds: list[str] | None = None, transport: httpx.AsyncBaseTransport | None = None,
                 clock: Any = time.time):
        self.db = db
        self.feeds = feeds or DEFAULT_FEEDS
        self.transport = transport
        self.clock = clock
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                db.execute(stmt)

    # -- lists ---------------------------------------------------------------
    def list_add(self, items: list[str], name: str = "shopping") -> list[dict[str, Any]]:
        name = (name or "shopping").strip().lower()[:40]
        added = []
        have = {r["text"].lower() for r in self.list_items(name)}
        for raw in items:
            text = (raw or "").strip()[:120]
            if not text or text.lower() in have:
                continue
            m = re.match(r"^(\d+(?:\.\d+)?\s*(?:x|kg|g|lb|lbs|l|ml|packs?|bags?|boxes?|bottles?|cans?|dozen)?)\s+(.+)$", text, re.I)
            qty, text = (m[1], m[2]) if m else ("", text)
            row = {"id": _id("li"), "list": name, "text": text, "qty": qty, "done": 0, "created_at": self.clock()}
            self.db.execute("INSERT INTO list_items(id,list,text,qty,done,created_at) VALUES(?,?,?,?,?,?)", tuple(row.values()))
            added.append(row)
            have.add(text.lower())
        return added

    def list_items(self, name: str = "shopping", include_done: bool = False) -> list[dict[str, Any]]:
        q = "SELECT * FROM list_items WHERE list=?" + ("" if include_done else " AND done=0") + " ORDER BY created_at"
        return self.db.query(q, ((name or "shopping").strip().lower(),))

    def list_check(self, which: str, name: str = "shopping") -> list[dict[str, Any]]:
        w = (which or "").strip().lower()
        rows = [r for r in self.list_items(name) if w in ("all", "everything") or w in r["text"].lower() or r["id"] == w]
        for r in rows:
            self.db.execute("UPDATE list_items SET done=1 WHERE id=?", (r["id"],))
        return rows

    def lists(self) -> list[str]:
        return [r["list"] for r in self.db.query("SELECT DISTINCT list FROM list_items WHERE done=0 ORDER BY list")]

    # -- birthdays -------------------------------------------------------------
    def birthday_save(self, name: str, date: str) -> dict[str, Any]:
        name = (name or "").strip()[:80]
        if not name:
            raise ToolError("Whose birthday?")
        mo, d, y = parse_birthday(date)
        self.db.execute("DELETE FROM birthdays WHERE lower(name)=lower(?)", (name,))
        row = {"id": _id("bd"), "name": name, "month": mo, "day": d, "year": y, "created_at": self.clock()}
        self.db.execute("INSERT INTO birthdays(id,name,month,day,year,created_at) VALUES(?,?,?,?,?,?)", tuple(row.values()))
        return row

    def birthdays_upcoming(self, within_days: int = 30, today: dt.date | None = None) -> list[dict[str, Any]]:
        today = today or dt.date.fromtimestamp(self.clock())
        out = []
        for r in self.db.query("SELECT * FROM birthdays"):
            n = days_until(r["month"], r["day"], today)
            if n <= within_days:
                turning = (today.year + (1 if (r["month"], r["day"]) < (today.month, today.day) else 0)) - r["year"] if r["year"] else None
                out.append({**r, "in_days": n, "turning": turning})
        return sorted(out, key=lambda r: r["in_days"])

    # -- money -----------------------------------------------------------------
    def money_add(self, amount: float, category: str, currency: str = "TTD", note: str = "", kind: str = "spent") -> dict[str, Any]:
        if not amount or amount <= 0 or amount > 10_000_000:
            raise ToolError("Give an amount above zero.")
        row = {"id": _id("mn"), "amount": round(float(amount), 2), "currency": (currency or "TTD").upper()[:5],
               "category": (category or "other").strip().lower()[:40], "note": (note or "")[:200],
               "kind": "earned" if kind == "earned" else "spent", "at": self.clock()}
        self.db.execute("INSERT INTO money(id,amount,currency,category,note,kind,at) VALUES(?,?,?,?,?,?,?)", tuple(row.values()))
        return row

    def money_summary(self, days: int = 30) -> dict[str, Any]:
        since = self.clock() - days * 86400
        rows = self.db.query("SELECT * FROM money WHERE at >= ? ORDER BY at", (since,))
        by: dict[str, dict[str, float]] = {}
        totals: dict[str, dict[str, float]] = {}
        for r in rows:
            cur = r["currency"]
            totals.setdefault(cur, {"spent": 0.0, "earned": 0.0})[r["kind"]] += r["amount"]
            if r["kind"] == "spent":
                by.setdefault(cur, {}).setdefault(r["category"], 0.0)
                by[cur][r["category"]] += r["amount"]
        return {"days": days, "entries": len(rows), "totals": totals,
                "by_category": {c: dict(sorted(v.items(), key=lambda kv: -kv[1])) for c, v in by.items()}}

    # -- habits ----------------------------------------------------------------
    def habit_done(self, habit: str, day: str | None = None) -> dict[str, Any]:
        h = (habit or "").strip().lower()[:60]
        if not h:
            raise ToolError("Which habit?")
        self.db.execute("INSERT OR IGNORE INTO habit_log(habit, day) VALUES(?, ?)", (h, day or _day(self.clock())))
        return {"habit": h, "streak": self.streak(h)}

    def streak(self, habit: str) -> int:
        days = {r["day"] for r in self.db.query("SELECT day FROM habit_log WHERE habit=?", (habit.lower(),))}
        d = dt.date.fromtimestamp(self.clock())
        if d.isoformat() not in days:
            d -= dt.timedelta(days=1)  # today not done yet: the streak still counts up to yesterday
        n = 0
        while d.isoformat() in days:
            n += 1
            d -= dt.timedelta(days=1)
        return n

    def habits(self) -> list[dict[str, Any]]:
        today = _day(self.clock())
        out = []
        for r in self.db.query("SELECT habit, COUNT(*) AS n, MAX(day) AS last FROM habit_log GROUP BY habit ORDER BY habit"):
            out.append({"habit": r["habit"], "times": r["n"], "last": r["last"], "done_today": r["last"] == today, "streak": self.streak(r["habit"])})
        return out

    # -- study cards (learning coach) -------------------------------------------
    def card_add(self, deck: str, front: str, back: str) -> dict[str, Any]:
        if not (front or "").strip() or not (back or "").strip():
            raise ToolError("A card needs a question and an answer.")
        row = {"id": _id("sc"), "deck": (deck or "general").strip().lower()[:40], "front": front.strip()[:300], "back": back.strip()[:600],
               "box": 0, "due_at": self.clock(), "created_at": self.clock()}
        self.db.execute("INSERT INTO study_cards(id,deck,front,back,box,due_at,created_at) VALUES(?,?,?,?,?,?,?)", tuple(row.values()))
        return row

    def card_next(self, deck: str = "") -> dict[str, Any] | None:
        q = "SELECT * FROM study_cards WHERE due_at <= ?" + (" AND deck=?" if deck else "") + " ORDER BY due_at LIMIT 1"
        return self.db.query_one(q, (self.clock(), deck.strip().lower()) if deck else (self.clock(),))

    def card_grade(self, cid: str, knew_it: bool) -> dict[str, Any]:
        c = self.db.query_one("SELECT * FROM study_cards WHERE id=?", (cid,))
        if not c:
            raise ToolError("No study card has that id.")
        box = min(c["box"] + 1, len(BOX_DAYS) - 1) if knew_it else 0
        due = self.clock() + (BOX_DAYS[box] * 86400 if box else 600)  # a missed card comes back in 10 minutes
        self.db.execute("UPDATE study_cards SET box=?, due_at=? WHERE id=?", (box, due, cid))
        return {**c, "box": box, "due_at": due}

    def decks(self) -> list[dict[str, Any]]:
        return self.db.query("SELECT deck, COUNT(*) AS cards, SUM(CASE WHEN due_at <= ? THEN 1 ELSE 0 END) AS due FROM study_cards GROUP BY deck",
                             (self.clock(),))

    # -- news ------------------------------------------------------------------
    async def headlines(self, limit: int = 6) -> dict[str, Any]:
        got, errors = [], []
        async with httpx.AsyncClient(timeout=10, transport=self.transport, follow_redirects=True,
                                     headers={"user-agent": "Mozilla/5.0 Atlas"}) as c:
            for url in self.feeds:
                try:
                    r = await c.get(url)
                    r.raise_for_status()
                    for h in parse_feed(r.text, limit):
                        h["source"] = httpx.URL(url).host
                        got.append(h)
                except (httpx.HTTPError, ET.ParseError) as exc:
                    errors.append(f"{httpx.URL(url).host}: {type(exc).__name__}")
                if len(got) >= limit:
                    break
        return {"headlines": got[:limit], "errors": errors}

    # -- wrap-up -----------------------------------------------------------------
    def wrap_up(self) -> dict[str, Any]:
        start = dt.datetime.combine(dt.date.fromtimestamp(self.clock()), dt.time()).timestamp()
        done = self.db.query("SELECT text FROM todos WHERE done=1 AND done_at >= ?", (start,)) if self._has("todos") else []
        still = self.db.query("SELECT text FROM todos WHERE done=0 ORDER BY created_at LIMIT 10") if self._has("todos") else []
        runs = self.db.query("SELECT objective, status FROM runs WHERE updated_at >= ? ORDER BY updated_at", (start,)) if self._has("runs") else []
        spent = self.db.query("SELECT currency, SUM(amount) AS total FROM money WHERE kind='spent' AND at >= ? GROUP BY currency", (start,))
        habits = self.habits()
        return {"todos_done": [r["text"] for r in done], "todos_open": [r["text"] for r in still],
                "tasks": [f"{r['objective'][:100]} ({r['status']})" for r in runs], "spent_today": {r["currency"]: round(r["total"], 2) for r in spent},
                "habits_done": [h["habit"] for h in habits if h["done_today"]], "habits_missed": [h["habit"] for h in habits if not h["done_today"]],
                "birthdays_tomorrow": [b["name"] for b in self.birthdays_upcoming(1) if b["in_days"] == 1]}

    def _has(self, table: str) -> bool:
        return bool(self.db.query_one("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)))


def build_life_tools(life: Life) -> dict[str, Tool]:
    s, n, b = {"type": "string"}, {"type": "number"}, {"type": "boolean"}

    async def list_add(a: dict[str, Any]) -> ToolResult:
        items = a.get("items") or [a.get("item", "")]
        added = life.list_add([str(i) for i in items], a.get("list") or "shopping")
        name = (a.get("list") or "shopping").lower()
        if not added:
            return ToolResult(True, f"Those are already on the {name} list.", {"added": []})
        return ToolResult(True, f"Added to the {name} list: " + ", ".join(f"{r['qty']} {r['text']}".strip() for r in added) + ".", {"added": added})

    async def list_show(a: dict[str, Any]) -> ToolResult:
        name = (a.get("list") or "shopping").lower()
        rows = life.list_items(name)
        others = [x for x in life.lists() if x != name]
        text = "\n".join(f"- {r['qty']} {r['text']}".replace("-  ", "- ") for r in rows) or f"The {name} list is empty."
        if others:
            text += f"\nOther lists: {', '.join(others)}."
        return ToolResult(True, text, {"items": rows})

    async def list_check(a: dict[str, Any]) -> ToolResult:
        rows = life.list_check(a.get("which", ""), a.get("list") or "shopping")
        return ToolResult(bool(rows), ("Ticked off: " + ", ".join(r["text"] for r in rows) + ".") if rows else "Nothing on the list matched.", {"done": len(rows)})

    async def birthday_save(a: dict[str, Any]) -> ToolResult:
        r = life.birthday_save(a.get("name", ""), a.get("date", ""))
        when = dt.date(2000, r["month"], r["day"]).strftime("%d %B").lstrip("0")
        return ToolResult(True, f"Saved {r['name']}'s birthday: {when}{' ' + str(r['year']) if r['year'] else ''}.", {"birthday": r})

    async def birthdays(a: dict[str, Any]) -> ToolResult:
        rows = life.birthdays_upcoming(int(a.get("within_days") or 30))
        def line(r):
            when = "today" if r["in_days"] == 0 else "tomorrow" if r["in_days"] == 1 else f"in {r['in_days']} days"
            return f"- {r['name']}: {when}" + (f", turning {r['turning']}" if r["turning"] else "")
        return ToolResult(True, "\n".join(line(r) for r in rows) or "No birthdays coming up in that time.", {"birthdays": rows})

    async def money_add(a: dict[str, Any]) -> ToolResult:
        r = life.money_add(float(a.get("amount") or 0), a.get("category", ""), a.get("currency") or "TTD", a.get("note", ""), a.get("kind") or "spent")
        return ToolResult(True, f"Logged: {r['kind']} {r['amount']:,.2f} {r['currency']} on {r['category']}.", {"entry": r})

    async def money_summary(a: dict[str, Any]) -> ToolResult:
        m = life.money_summary(int(a.get("days") or 30))
        if not m["entries"]:
            return ToolResult(True, f"Nothing logged in the last {m['days']} days.", m)
        lines = []
        for cur, t in m["totals"].items():
            lines.append(f"{cur}: spent {t['spent']:,.2f}, earned {t['earned']:,.2f} in the last {m['days']} days.")
            for cat, v in list(m["by_category"].get(cur, {}).items())[:6]:
                lines.append(f"  - {cat}: {v:,.2f}")
        return ToolResult(True, "\n".join(lines) + "\nOnly what you've told Atlas is counted; it doesn't read your bank.", m)

    async def habit_done(a: dict[str, Any]) -> ToolResult:
        r = life.habit_done(a.get("habit", ""))
        return ToolResult(True, f"Logged {r['habit']} for today. Streak: {r['streak']} day{'s' if r['streak'] != 1 else ''}.", r)

    async def habits(a: dict[str, Any]) -> ToolResult:
        rows = life.habits()
        text = "\n".join(f"- {h['habit']}: streak {h['streak']}, {'done' if h['done_today'] else 'not yet'} today" for h in rows)
        return ToolResult(True, text or "No habits logged yet. Say \"I walked today\" to start one.", {"habits": rows})

    async def study_add(a: dict[str, Any]) -> ToolResult:
        cards = a.get("cards") or [{"front": a.get("front", ""), "back": a.get("back", "")}]
        made = [life.card_add(a.get("deck") or "general", c.get("front", ""), c.get("back", "")) for c in cards[:50]]
        return ToolResult(True, f"Added {len(made)} card{'s' if len(made) != 1 else ''} to the {made[0]['deck']} deck.", {"cards": made})

    async def study_next(a: dict[str, Any]) -> ToolResult:
        c = life.card_next(a.get("deck", ""))
        if not c:
            decks = life.decks()
            return ToolResult(True, "Nothing is due right now." + (" Decks: " + ", ".join(f"{d['deck']} ({d['cards']})" for d in decks) if decks else ""), {"card": None})
        return ToolResult(True, f"Question ({c['deck']}): {c['front']}\nAsk the user, wait for their answer, then reveal: {c['back']}\n"
                                f"Then call study_grade with id {c['id']}.", {"card": c})

    async def study_grade(a: dict[str, Any]) -> ToolResult:
        c = life.card_grade(a.get("id", ""), bool(a.get("knew_it")))
        when = "in 10 minutes" if c["box"] == 0 else f"in {BOX_DAYS[c['box']]} day{'s' if BOX_DAYS[c['box']] != 1 else ''}"
        return ToolResult(True, f"Next time for that card: {when}.", {"card": c})

    async def news(a: dict[str, Any]) -> ToolResult:
        h = await life.headlines(int(a.get("count") or 6))
        if not h["headlines"]:
            return ToolResult(False, "No news feed answered (" + "; ".join(h["errors"] or ["no items"]) + "). Don't make up headlines.", h)
        text = "\n".join(f"- {x['title']} ({x['source']})" for x in h["headlines"])
        return ToolResult(True, text + "\nThese are headlines only; say the source if you repeat one.", h)

    async def wrap_up(a: dict[str, Any]) -> ToolResult:
        w = life.wrap_up()
        parts = [
            "Done today: " + ("; ".join(w["todos_done"]) or "no to-dos ticked off"),
            "Tasks Atlas ran today: " + ("; ".join(w["tasks"]) or "none"),
            "Still open: " + ("; ".join(w["todos_open"][:5]) or "nothing"),
            "Spent today: " + (", ".join(f"{v:,.2f} {k}" for k, v in w["spent_today"].items()) or "nothing logged"),
            "Habits done: " + (", ".join(w["habits_done"]) or "none") + (". Not yet: " + ", ".join(w["habits_missed"]) if w["habits_missed"] else ""),
        ]
        if w["birthdays_tomorrow"]:
            parts.append("Birthdays tomorrow: " + ", ".join(w["birthdays_tomorrow"]))
        return ToolResult(True, "\n".join(parts) + "\nGive this back as a short, warm evening wrap-up; suggest one thing for tomorrow.", w)

    item = {"type": "array", "items": s}
    card = {"type": "array", "items": {"type": "object", "properties": {"front": s, "back": s}}}
    return {
        "list_add": Tool("list_add", "Add items to the shopping list (or another named list, like 'hardware'), e.g. ['2 milk', 'bread'].",
                         _obj({"items": item, "list": s}, ["items"]), lambda a: Risk.PERSONAL, list_add, "lists"),
        "list_show": Tool("list_show", "Show the shopping list (or another named list).", _obj({"list": s}, []), lambda a: Risk.READ, list_show, "lists"),
        "list_check": Tool("list_check", "Tick items off a list once bought ('milk', or 'all').", _obj({"which": s, "list": s}, ["which"]),
                           lambda a: Risk.PERSONAL, list_check, "lists"),
        "birthday_save": Tool("birthday_save", "Remember someone's birthday, e.g. Mom, 'March 4' or '1962-03-04'.", _obj({"name": s, "date": s}, ["name", "date"]),
                              lambda a: Risk.PERSONAL, birthday_save, "personal"),
        "birthdays": Tool("birthdays", "Birthdays coming up (default: the next 30 days).", _obj({"within_days": n}, []), lambda a: Risk.READ, birthdays, "personal"),
        "money_add": Tool("money_add", "Log money spent or earned: 'spent 120 TTD on groceries'. Currency defaults to TTD.",
                          _obj({"amount": n, "category": s, "currency": s, "note": s, "kind": {"type": "string", "enum": ["spent", "earned"]}}, ["amount", "category"]),
                          lambda a: Risk.PERSONAL, money_add, "money"),
        "money_summary": Tool("money_summary", "What was spent and earned, by category, over the last N days (default 30).", _obj({"days": n}, []),
                              lambda a: Risk.READ, money_summary, "money"),
        "habit_done": Tool("habit_done", "Log a habit as done today ('walked', 'drank water', 'read'), and get the streak.", _obj({"habit": s}, ["habit"]),
                           lambda a: Risk.PERSONAL, habit_done, "habits"),
        "habits": Tool("habits", "All habits with their streaks and whether they're done today.", _obj({}, []), lambda a: Risk.READ, habits, "habits"),
        "study_add": Tool("study_add", "Add study cards (question and answer) to a deck; write good cards from what the user wants to learn.",
                          _obj({"deck": s, "cards": card, "front": s, "back": s}, []), lambda a: Risk.PERSONAL, study_add, "learning"),
        "study_next": Tool("study_next", "The next study card that's due, to quiz the user.", _obj({"deck": s}, []), lambda a: Risk.READ, study_next, "learning"),
        "study_grade": Tool("study_grade", "Record whether the user knew the card; cards they know come back later, missed ones soon.",
                            _obj({"id": s, "knew_it": b}, ["id", "knew_it"]), lambda a: Risk.PERSONAL, study_grade, "learning"),
        "news_headlines": Tool("news_headlines", "Today's top news headlines from free RSS feeds, with their source.", _obj({"count": n}, []),
                               lambda a: Risk.READ, news, "daily"),
        "daily_wrap_up": Tool("daily_wrap_up", "The evening wrap-up: what got done today, what's still open, spending, habits, tomorrow's birthdays.",
                              _obj({}, []), lambda a: Risk.READ, wrap_up, "daily"),
    }
