"""Watchtower: keep an eye on a web page, a price or a flight fare, and speak up only when it really changes.

What the person asked for (Mission 6 W, features 29 and 32): website monitoring, user-selected watches, change
detection with a short summary, no duplicate alerts, evidence, frequency controls, pause and stop.

How it works:
- A watch is saved in Atlas's own database (kv "watches"); nothing runs on a remote server.
- Every few minutes the loop checks watches that are due (each has its own interval, 1 hour to 7 days).
- page: the page text (or the part about what the person cares about) is compared with the last check. Small
  edits such as a changing clock or a counter don't count: the text must differ by more than a few percent.
- price: the first price near what the person cares about is read from the page. An alert needs a change of at
  least `min_change_pct` (default 1%) or crossing below the person's target price.
- flight: the cheapest fare from flight_search; same rules as price.
- An alert goes to the app as a notice, with the old and new value, the address and the time it was seen. The
  same value is never announced twice. A failing check is reported once after three failures in a row, not every
  time, and keeps its schedule.

It only reads public pages (the same reader as read_link, which refuses home-network addresses) and never logs
in, buys or books anything.
"""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import re
import time
import uuid
from typing import Any, Callable

from .context import focus as focus_text
from .db import Database
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

KINDS = ("page", "price", "flight")
MIN_HOURS, MAX_HOURS = 1.0, 168.0
MAX_WATCHES = 25
PAGE_CHANGE = 0.03  # at least 3% of the watched text must differ to count as a change
_PRICE = re.compile(r"(?:(US\$|TT\$|C\$|A\$|\$|£|€|USD|TTD|EUR|GBP|CAD)\s?(\d{1,3}(?:[,\s]\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?))"
                    r"|(?:(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)\s?(USD|TTD|EUR|GBP|CAD|dollars))", re.I)


_PRICE_WORD = re.compile(r"\b(price|now|sale|our price|buy for|costs?)\b", re.I)
_NOT_PRICE = re.compile(r"\b(delivery|shipping|orders? over|save|off|was|coupon|per month|/mo)\b", re.I)


def find_price(text: str, near: str = "") -> tuple[float, str] | None:
    """A price in `text`: the one in the sentence that best matches `near` (the product), else the first one.
    Returns (amount, the words it was read from)."""
    from .context import _words

    q = _words(near)
    best: tuple[float, int, re.Match[str]] | None = None
    chunks = re.split(r"(?<=[.!?])\s+|\n+", text[:40000])
    for i, chunk in enumerate(chunks):
        m = _PRICE.search(chunk)
        if not m:
            continue
        # The product name is often in the sentence before the price ("Sony headphones. Price: $399.").
        score = len((_words(chunk) | _words(chunks[i - 1] if i else "")) & q) if q else 0
        score += 1 if _PRICE_WORD.search(chunk) else 0
        score -= 2 if _NOT_PRICE.search(chunk) else 0
        if best is None or score > best[0]:
            best = (score, i, m)
    if best is None:
        return None
    m = best[2]
    try:
        return float(re.sub(r"[,\s]", "", m.group(2) or m.group(3))), m.group(0).strip()
    except ValueError:
        return None


def _norm(text: str) -> str:
    text = re.sub(r"\d{1,2}:\d{2}(:\d{2})?\s*(am|pm)?", " ", text, flags=re.I)  # clocks change on every visit
    return re.sub(r"\s+", " ", text).strip().lower()


def _hours(v: Any, default: float = 24.0) -> float:
    try:
        h = float(v)
    except (TypeError, ValueError):
        h = default
    return max(MIN_HOURS, min(MAX_HOURS, h))


class Watchtower:
    def __init__(self, db: Database, reader: Any, flights: Any = None, notify: Callable[[dict[str, Any]], None] | None = None,
                 clock: Callable[[], float] = time.time):
        self.db = db
        self.reader = reader
        self.flights = flights
        self.notify = notify or (lambda n: None)
        self.clock = clock
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    # -- storage ------------------------------------------------------------
    def all(self) -> list[dict[str, Any]]:
        return self.db.get_kv("watches", []) or []

    def _save_all(self, rows: list[dict[str, Any]]) -> None:
        self.db.set_kv("watches", rows)

    def get(self, ref: str) -> dict[str, Any]:
        ref = (ref or "").strip().lower()
        rows = self.all()
        w = next((w for w in rows if w["id"] == ref), None) or next((w for w in rows if ref and ref in w["name"].lower()), None)
        if not w:
            names = ", ".join(f"{w['name']} ({w['id']})" for w in rows) or "none yet"
            raise ToolError(f"No watch matches {ref!r}. Watches: {names}.")
        return w

    def _put(self, w: dict[str, Any]) -> None:
        rows = [x for x in self.all() if x["id"] != w["id"]]
        self._save_all([*rows, w])

    def add(self, a: dict[str, Any]) -> dict[str, Any]:
        kind = (a.get("kind") or "page").lower()
        if kind not in KINDS:
            raise ToolError("kind must be page, price or flight.")
        if len(self.all()) >= MAX_WATCHES:
            raise ToolError(f"Atlas watches at most {MAX_WATCHES} things at once. Remove one first.")
        target: dict[str, Any]
        if kind == "flight":
            for k in ("origin", "destination", "depart_date"):
                if not a.get(k):
                    raise ToolError("A flight watch needs origin, destination and depart_date (YYYY-MM-DD).")
            target = {k: a[k] for k in ("origin", "destination", "depart_date", "return_date", "adults", "currency") if a.get(k)}
            name = a.get("name") or f"Fares {a['origin']} to {a['destination']} on {a['depart_date']}"
        else:
            url = (a.get("url") or "").strip()
            if not re.match(r"^https?://\S+$", url):
                raise ToolError("Give the full web address to watch, starting with https://")
            target = {"url": url}
            name = a.get("name") or (f"Price at {url}" if kind == "price" else f"Changes at {url}")
        target_price = a.get("target_price")
        w = {"id": uuid.uuid4().hex[:6], "name": str(name)[:80], "kind": kind, "target": target,
             "about": (a.get("about") or "")[:200], "every_hours": _hours(a.get("every_hours")),
             "min_change_pct": max(0.0, float(a.get("min_change_pct") or 1.0)),
             "target_price": float(target_price) if target_price not in (None, "") else None,
             "created": self.clock(), "paused": False, "last_check": None, "value": None, "excerpt": "",
             "alerted_value": None, "fails": 0, "history": []}
        self._put(w)
        return w

    def remove(self, ref: str) -> dict[str, Any]:
        w = self.get(ref)
        self._save_all([x for x in self.all() if x["id"] != w["id"]])
        return w

    def pause(self, ref: str, paused: bool = True) -> dict[str, Any]:
        w = self.get(ref)
        w["paused"] = paused
        self._put(w)
        return w

    def due(self) -> list[dict[str, Any]]:
        from .privacy import privacy_on
        if privacy_on(self.db):
            return []  # Privacy Mode: no checks go out to websites
        now = self.clock()
        return [w for w in self.all() if not w["paused"] and (w["last_check"] is None or now - w["last_check"] >= w["every_hours"] * 3600)]

    # -- checking -----------------------------------------------------------
    async def _observe(self, w: dict[str, Any]) -> dict[str, Any]:
        """What the watched thing looks like now: {value, excerpt, url}."""
        if w["kind"] == "flight":
            if self.flights is None:
                raise ToolError("Flight watches need Atlas's browser, which is turned off.")
            res = await self.flights.search(w["target"])
            rows = [r for day in res.data.get("results", []) for r in day.get("rows", [])]
            if not rows:
                raise ToolError(res.output.splitlines()[-2] if res.output else "No fares could be read.")
            best = min(rows, key=lambda r: r["price"])
            return {"value": best["price"], "excerpt": f"{best['price']:,.0f} {best['currency']} with {best.get('airline', '?')}",
                    "url": res.data.get("url"), "currency": best["currency"]}
        page = await self.reader.read(w["target"]["url"])
        text = page.get("text") or ""
        if w["kind"] == "price":
            hit = find_price(text, w["about"] or page.get("title") or "")
            if not hit:
                raise ToolError("No price could be found on the page" + (f" near {w['about']!r}" if w["about"] else "") + ".")
            return {"value": hit[0], "excerpt": hit[1], "url": page.get("url") or w["target"]["url"]}
        part = focus_text(text, w["about"], 3000) if w["about"] else text[:6000]
        return {"value": hashlib.sha256(_norm(part).encode()).hexdigest()[:16], "excerpt": part[:3000],
                "url": page.get("url") or w["target"]["url"]}

    def _meaningful(self, w: dict[str, Any], new: dict[str, Any]) -> str | None:
        """A one-line description of the change, or None when it isn't worth an alert."""
        old = w["value"]
        if old is None or new["value"] == w["alerted_value"]:
            return None
        if w["kind"] == "page":
            if new["value"] == old:
                return None
            ratio = difflib.SequenceMatcher(None, _norm(w["excerpt"])[:4000], _norm(new["excerpt"])[:4000]).ratio()
            if 1 - ratio < PAGE_CHANGE:
                return None
            added = [s for s in re.split(r"(?<=[.!?])\s+", new["excerpt"]) if s and s not in w["excerpt"]][:2]
            return "The page changed" + (": now it says \"" + " ".join(added)[:240] + "\"" if added else ".")
        old_v, new_v = float(old), float(new["value"])
        tp = w.get("target_price")
        if tp is not None and new_v <= tp < old_v:
            return f"Down to {new_v:,.2f}, at or below your target of {tp:,.2f} (was {old_v:,.2f})."
        if old_v and abs(new_v - old_v) / old_v * 100 >= w["min_change_pct"]:
            pct = (new_v - old_v) / old_v * 100
            return f"{'Down' if new_v < old_v else 'Up'} {abs(pct):.1f}%: {old_v:,.2f} to {new_v:,.2f}."
        return None

    async def check(self, w: dict[str, Any]) -> dict[str, Any]:
        """Check one watch now. Returns {"changed": bool, "summary": str, ...}; never raises for a site problem."""
        async with self._lock:
            w = self.get(w["id"])
            now = self.clock()
            w["last_check"] = now
            try:
                new = await self._observe(w)
            except Exception as exc:  # noqa: BLE001 - a site problem is reported, not thrown
                w["fails"] += 1
                msg = str(exc)[:200]
                if w["fails"] == 3:
                    self.notify({"kind": "watch", "text": f"Watching \"{w['name']}\" has failed 3 times in a row: {msg}", "at": now})
                w["history"] = [*w["history"], {"at": now, "error": msg}][-10:]
                self._put(w)
                return {"changed": False, "error": msg, "watch": w}
            w["fails"] = 0
            first = w["value"] is None
            summary = self._meaningful(w, new)
            if summary:
                w["alerted_value"] = new["value"]
                text = f"{w['name']}: {summary} Seen {time.strftime('%H:%M on %d %b', time.localtime(now))}. Source: {new['url']}"
                self.notify({"kind": "watch", "text": text, "at": now, "url": new["url"], "watch": w["id"]})
                w["history"] = [*w["history"], {"at": now, "value": new["value"], "summary": summary, "url": new["url"]}][-10:]
            elif first:
                w["alerted_value"] = new["value"]
                w["history"] = [*w["history"], {"at": now, "value": new["value"], "summary": "first look", "url": new["url"]}][-10:]
            w["value"], w["excerpt"] = new["value"], new["excerpt"]
            self._put(w)
            return {"changed": bool(summary), "first": first, "summary": summary or ("Saved the first look." if first else "No meaningful change."),
                    "value": new["value"], "excerpt": new["excerpt"][:300], "url": new["url"], "watch": w}

    async def loop(self, every: float = 300.0) -> None:
        while True:
            try:
                for w in self.due():
                    await self.check(w)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001, S110 - one bad watch must not stop the others
                pass
            await asyncio.sleep(every)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.get_running_loop().create_task(self.loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None


def _describe(w: dict[str, Any]) -> str:
    state = "paused" if w["paused"] else f"every {w['every_hours']:g} h"
    last = "not checked yet" if w["last_check"] is None else f"last {time.strftime('%d %b %H:%M', time.localtime(w['last_check']))}"
    val = "" if w["value"] is None or w["kind"] == "page" else f", now {w['value']:,.2f}"
    tgt = f", target {w['target_price']:,.2f}" if w.get("target_price") is not None else ""
    return f"- {w['name']} [{w['id']}] ({w['kind']}, {state}, {last}{val}{tgt})"


def build_watch_tools(wt: Watchtower) -> dict[str, Tool]:
    async def add(a: dict[str, Any]) -> ToolResult:
        w = wt.add(a)
        first = await wt.check(w)
        tail = f" First look: {first['summary']}" if not first.get("error") else f" The first check failed: {first['error']}"
        if not first.get("error") and w["kind"] != "page":
            tail += f" ({first['excerpt']})"
        return ToolResult(True, f"Watching \"{w['name']}\" every {w['every_hours']:g} hours. I'll only tell you when it really "
                                f"changes.{tail}", {"watch": first["watch"], "url": first.get("url")})

    async def lst(a: dict[str, Any]) -> ToolResult:
        rows = wt.all()
        return ToolResult(True, "\n".join(_describe(w) for w in rows) or "Nothing is being watched.", {"count": len(rows)})

    async def remove(a: dict[str, Any]) -> ToolResult:
        w = wt.remove(a["watch"])
        return ToolResult(True, f"Stopped watching \"{w['name']}\".", {"id": w["id"]})

    async def pause(a: dict[str, Any]) -> ToolResult:
        w = wt.pause(a["watch"], bool(a.get("paused", True)))
        return ToolResult(True, f"{'Paused' if w['paused'] else 'Resumed'} \"{w['name']}\".", {"id": w["id"]})

    async def check(a: dict[str, Any]) -> ToolResult:
        r = await wt.check(wt.get(a["watch"]))
        if r.get("error"):
            return ToolResult(False, f"Couldn't check it: {r['error']}", {})
        return ToolResult(True, f"{r['watch']['name']}: {r['summary']} Source: {r['url']}", {"url": r["url"], "changed": r["changed"]})

    s, n = {"type": "string"}, {"type": "number"}
    return {
        "watch_add": Tool(
            "watch_add",
            "Keep an eye on something and alert the person only when it really changes: a web page (kind page), a price on "
            "a page (kind price, with about = which product), or a flight fare (kind flight, with origin, destination, "
            "depart_date). every_hours from 1 to 168 (default 24). target_price alerts when the price drops to it.",
            _obj({"kind": {"type": "string", "enum": list(KINDS)}, "url": s, "about": s, "name": s, "every_hours": n,
                  "target_price": n, "min_change_pct": n, "origin": s, "destination": s, "depart_date": s, "return_date": s},
                 ["kind"]),
            lambda a: Risk.PERSONAL, add, "watch"),
        "watch_list": Tool("watch_list", "What Atlas is watching, how often, and the latest value.", _obj({}, []),
                           lambda a: Risk.READ, lst, "watch"),
        "watch_check": Tool("watch_check", "Check one watch right now (by name or id).", _obj({"watch": s}, ["watch"]),
                            lambda a: Risk.READ, check, "watch"),
        "watch_pause": Tool("watch_pause", "Pause (paused true) or resume (paused false) a watch.",
                            _obj({"watch": s, "paused": {"type": "boolean"}}, ["watch"]), lambda a: Risk.PERSONAL, pause, "watch"),
        "watch_remove": Tool("watch_remove", "Stop watching something.", _obj({"watch": s}, ["watch"]), lambda a: Risk.PERSONAL, remove, "watch"),
    }
