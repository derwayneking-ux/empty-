"""Flight search: real fares from a live source, with times, stops, duration, the source link and the time seen.

Why this way (researched 2026-11-26):
- Amadeus Self-Service, the usual free flight API, was shut down on July 17, 2026; its keys no longer work.
- Other flight APIs (Duffel, Kiwi Tequila, Skyscanner, SerpApi) need a business account or charge per search.
- Google Flights shows prices from airlines and agencies for free, and its result list carries a full plain-English
  description of every flight for screen readers ("From 412 US dollars round trip total. 1 stop flight with ...").
  Atlas opens the search in its own browser, exactly as a person would, and reads those descriptions. That is one
  ordinary page view per search, from the person's own computer, never a bulk scrape.

Honesty rules built in:
- Every fare says where and when it was seen and that it is not booked or held. Nothing here can book or pay.
- If Google shows a consent page, a robot check or no results, the tool says exactly that and gives links to
  check by hand (Google Flights, Kayak, Skyscanner, Expedia), instead of inventing prices.
- Baggage is not in the result list; the tool says so rather than guessing.
"""

from __future__ import annotations

import asyncio
import base64
import re
import time
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote, quote_plus

from ..security import Risk
from . import Tool, ToolError, ToolResult, _obj

GOOGLE = "https://www.google.com/travel/flights?q={q}&curr={cur}&hl=en"

# Pulls the per-flight descriptions Google Flights writes for screen readers. Collected in the page itself.
COLLECT_JS = """
() => {
  const out = [];
  const seen = new Set();
  for (const el of document.querySelectorAll('[aria-label]')) {
    const t = (el.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim();
    if (t.length < 60 || seen.has(t)) continue;
    if (/(dollars|euros|pounds|TTD|USD|\\$)/i.test(t) && /(flight|Leaves|Departs)/i.test(t)) { seen.add(t); out.push(t); }
  }
  return out.slice(0, 60);
}
"""

_PRICE = re.compile(r"From\s+([\d,]+(?:\.\d+)?)\s+([A-Za-z][A-Za-z .]*?)(?:\s+(round trip|one way))?(?:\s+total)?\.", re.I)
_CARRIER = re.compile(r"(Nonstop|\d+\s+stops?)\s+flight with\s+([^.]+?)\.", re.I)
_LEAVES = re.compile(r"Leaves\s+(.+?)\s+at\s+(\d{1,2}:\d{2}\s*[AP]M)\s+on\s+(.+?)\s+and arrives at\s+(.+?)\s+at\s+(\d{1,2}:\d{2}\s*[AP]M)\s+on\s+(.+?)\.", re.I)
_DURATION = re.compile(r"Total duration\s+([^.]+?)\.", re.I)
_LAYOVER = re.compile(r"Layover \(\d+ of \d+\) is a\s+(.+?)\s+(?:overnight\s+)?layover at\s+(.+?)\s+in\s+(.+?)\.", re.I)
_ROBOT = re.compile(r"unusual traffic|not a robot|recaptcha|before you continue to google|consent\.google", re.I)

CURRENCY_WORDS = {"us dollars": "USD", "dollars": "USD", "euros": "EUR", "british pounds": "GBP", "pounds": "GBP",
                  "trinidad and tobago dollars": "TTD", "canadian dollars": "CAD"}


def parse_flight(label: str) -> dict[str, Any] | None:
    """One Google Flights description -> a structured row, or None when it isn't a flight with a price."""
    p = _PRICE.search(label)
    if not p:
        return None
    row: dict[str, Any] = {"price": float(p.group(1).replace(",", "")),
                           "currency": CURRENCY_WORDS.get(p.group(2).strip().lower(), p.group(2).strip()),
                           "trip": (p.group(3) or "").lower() or None}
    c = _CARRIER.search(label)
    if c:
        stops = c.group(1).lower()
        row["stops"] = 0 if stops.startswith("nonstop") else int(re.match(r"\d+", stops).group())
        row["airline"] = c.group(2).strip()
    lv = _LEAVES.search(label)
    if lv:
        row.update(depart_airport=lv.group(1).strip(), depart_time=lv.group(2).upper(), depart_day=lv.group(3).strip(),
                   arrive_airport=lv.group(4).strip(), arrive_time=lv.group(5).upper(), arrive_day=lv.group(6).strip())
    d = _DURATION.search(label)
    if d:
        row["duration"] = d.group(1).strip()
    lays = _LAYOVER.findall(label)
    if lays:
        row["layovers"] = [f"{dur} in {city}" for dur, _airport, city in lays]
    return row


def build_query(origin: str, destination: str, depart: str, return_date: str | None, adults: int, cabin: str) -> str:
    q = f"Flights from {origin} to {destination} on {depart}"
    q += f" returning {return_date}" if return_date else " one way"
    if adults > 1:
        q += f" for {adults} adults"
    if cabin and cabin != "economy":
        q += f" {cabin.replace('_', ' ')} class"
    return q


def check_links(origin: str, destination: str, depart: str, return_date: str | None) -> dict[str, str]:
    """Where to check by hand. Plain search links; none of them book anything."""
    o, d = origin.strip(), destination.strip()
    codes = bool(re.fullmatch(r"[A-Za-z]{3}", o) and re.fullmatch(r"[A-Za-z]{3}", d))
    links = {"Google Flights": GOOGLE.format(q=quote_plus(build_query(o, d, depart, return_date, 1, "economy")), cur="USD")}
    if codes:
        trip = f"{depart}/{return_date}" if return_date else depart
        links["Kayak"] = f"https://www.kayak.com/flights/{o.upper()}-{d.upper()}/{trip}"
        ymd = lambda s: s[2:].replace("-", "")  # noqa: E731 - Skyscanner wants yymmdd
        links["Skyscanner"] = (f"https://www.skyscanner.com/transport/flights/{o.lower()}/{d.lower()}/{ymd(depart)}/"
                               + (f"{ymd(return_date)}/" if return_date else ""))
    links["Expedia"] = ("https://www.expedia.com/Flights-Search?trip=" + ("roundtrip" if return_date else "oneway")
                        + f"&leg1=from:{quote(o)},to:{quote(d)},departure:{depart}"
                        + (f"&leg2=from:{quote(d)},to:{quote(o)},departure:{return_date}" if return_date else ""))
    return links


def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b, n = n & 0x7F, n >> 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _field(num: int, payload: bytes | int) -> bytes:
    if isinstance(payload, int):
        return _varint(num << 3) + _varint(payload)
    return _varint(num << 3 | 2) + _varint(len(payload)) + payload


SEAT = {"economy": 1, "premium_economy": 2, "business": 3, "first": 4}


def tfs_url(origin: str, dest: str, depart: str, ret: str | None, adults: int, cabin: str, currency: str) -> str | None:
    """Google Flights' own encoded search (the `tfs` parameter, the format the open-source fast-flights project reads).
    Only for three-letter airport codes. It names the exact airports, so it doesn't depend on Google parsing a sentence."""
    o, d = origin.strip().upper(), dest.strip().upper()
    if not (re.fullmatch(r"[A-Z]{3}", o) and re.fullmatch(r"[A-Z]{3}", d)):
        return None

    def leg(day: str, a: str, b: str) -> bytes:
        return _field(2, day.encode()) + _field(13, _field(2, a.encode())) + _field(14, _field(2, b.encode()))

    msg = _field(3, leg(depart, o, d))
    if ret:
        msg += _field(3, leg(ret, d, o))
    msg += _field(8, bytes([1]) * max(1, adults))  # passengers: ADULT, packed
    msg += _field(9, SEAT.get(cabin, 1)) + _field(19, 1 if ret else 2)  # seat; trip: round trip or one way
    return (f"https://www.google.com/travel/flights/search?tfs={quote(base64.b64encode(msg).decode(), safe='')}"
            f"&curr={currency}&hl=en")


def tfs_plain_url(exact: str) -> str:
    """The same exact search in the form the open-source fast-flights project sends (/travel/flights?tfs=...&tfu=...).
    A second way in for one-way searches, which came back empty from the /search form on 26 Nov."""
    tfs = exact.split("tfs=", 1)[1].split("&", 1)[0]
    rest = exact.split("&", 1)[1] if "&" in exact.split("tfs=", 1)[1] else "hl=en"
    return f"https://www.google.com/travel/flights?tfs={tfs}&tfu=EgQIABABIgA&{rest}"


def spoken_query(origin: str, destination: str, depart: str, adults: int, cabin: str) -> str:
    """One way, worded the way people type it ("One way flights from POS to MIA on December 27 2026")."""
    d = date.fromisoformat(depart)
    q = f"One way flights from {origin} to {destination} on {d.strftime('%B')} {d.day} {d.year}"
    if adults > 1:
        q += f" for {adults} adults"
    if cabin and cabin != "economy":
        q += f" {cabin.replace('_', ' ')} class"
    return q


ONE_WAY_UI_JS = """
async () => {
  // On a results page that works (the return search), switch "Round trip" to "One way" like a person would.
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const vis = (e) => e && e.offsetParent !== null;
  const box = [...document.querySelectorAll('[role=combobox], button, [aria-haspopup]')].find(
    (e) => vis(e) && /round trip|ticket type/i.test((e.getAttribute('aria-label') || '') + ' ' + e.textContent));
  if (!box) return 'no ticket-type control';
  box.click();
  await sleep(600);
  const opt = [...document.querySelectorAll('[role=option], li')].find((e) => vis(e) && /^\\s*one way\\s*$/i.test(e.textContent || ''));
  if (!opt) return 'no one-way option';
  opt.click();
  await sleep(800);
  const go = [...document.querySelectorAll('button')].find((e) => vis(e) && /^(search|done|explore)$/i.test((e.getAttribute('aria-label') || e.textContent || '').trim()));
  if (go) go.click();
  return 'switched';
}
"""


def _iso(day: str) -> str:
    try:
        return date.fromisoformat(day.strip()).isoformat()
    except ValueError as exc:
        raise ToolError(f"Dates must look like 2026-12-20 (got {day!r}).") from exc


class FlightSearch:
    def __init__(self, browser: Any, clock: Any = time.time, cache_seconds: float = 1800.0, url_template: str = GOOGLE):
        self.browser = browser
        self.url_template = url_template
        self.clock = clock
        self.cache_seconds = cache_seconds
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    async def _google(self, query: str, currency: str, url: str | None = None, switch_to_one_way: bool = False) -> dict[str, Any]:
        url = url or self.url_template.format(q=quote_plus(query), cur=currency)
        opened = await self.browser.open(url, session="travel", new_tab=True)
        tab = self.browser.tab(opened["tab"])
        page = tab.page
        labels: list[str] = []
        status = "ok"
        body = ""
        probe: list[str] = []
        switched = ""
        try:
            if switch_to_one_way:
                for _ in range(20):  # wait for the page's controls, then switch the ticket type
                    switched = await page.evaluate(ONE_WAY_UI_JS)
                    if switched == "switched":
                        break
                    await asyncio.sleep(0.5)
                if switched != "switched":
                    return {"url": url, "status": "no_results", "rows": [], "raw": [], "page_said": f"one-way switch: {switched}"}
                await asyncio.sleep(1.5)  # the old (return) list is replaced by the one-way list
            for _ in range(40):  # results stream in; give them up to ~20 s (busy routes like New York-London are slower)
                labels = await page.evaluate(COLLECT_JS)
                if labels:
                    await asyncio.sleep(1.0)  # let the rest of the list arrive
                    labels = await page.evaluate(COLLECT_JS)
                    break
                body = (await page.locator("body").inner_text(timeout=5000))[:4000]
                if _ROBOT.search(body) or _ROBOT.search(page.url):
                    status = "blocked"
                    break
                await asyncio.sleep(0.5)
            else:
                status = "no_results"
            if status == "no_results" or (labels and not any(parse_flight(t) for t in labels)):
                try:  # one-way searches came back empty on GitHub's Windows machine; keep what was there for diagnosis
                    probe = await page.evaluate("() => [...document.querySelectorAll('[aria-label]')].map(e => e.getAttribute('aria-label'))"
                                                ".filter(t => t && t.length > 50).slice(0, 8).map(t => t.slice(0, 200))")
                except Exception:  # noqa: BLE001 - diagnosis only
                    probe = []
        finally:
            try:
                await self.browser.close_tab(opened["tab"])
            except Exception:  # noqa: BLE001
                pass
        rows = [r for r in (parse_flight(t) for t in labels) if r]
        if labels and not rows:
            status = "unparsed"
        if switch_to_one_way:
            # Never pass a return fare off as a one-way fare: rows that say "round trip" are dropped.
            rows = [r for r in rows if r.get("trip") != "round trip"]
            if labels and not rows and status == "ok":
                status = "unparsed"
        out = {"url": url, "status": status, "rows": rows, "raw": labels[:3] if status == "unparsed" else []}
        if switch_to_one_way:
            out["how"] = "switched the ticket type to one way on the results page"
        if status in ("no_results", "blocked"):
            out["page_said"] = " ".join(body.split())[:300]  # what the page showed instead, so the cause can be read
        if status in ("no_results", "unparsed"):
            out["aria_sample"] = probe  # the long descriptions the page did have, to see why none matched
        return out

    async def search(self, a: dict[str, Any]) -> ToolResult:
        origin = (a.get("origin") or "").strip()
        dest = (a.get("destination") or "").strip()
        if not origin or not dest:
            raise ToolError("Say where from and where to (city names or airport codes like POS and MIA).")
        depart = _iso(a.get("depart_date") or "")
        ret = _iso(a["return_date"]) if a.get("return_date") else None
        if date.fromisoformat(depart) < date.today():
            raise ToolError(f"{depart} is in the past.")
        adults = max(1, min(int(a.get("adults") or 1), 9))
        cabin = (a.get("cabin") or "economy").lower()
        currency = (a.get("currency") or "USD").upper()[:3]
        flex = max(0, min(int(a.get("flexible_days") or 0), 3))
        limit = max(1, min(int(a.get("max_results") or 6), 12))
        days = [depart] if not flex else [(date.fromisoformat(depart) + timedelta(days=k)).isoformat() for k in range(-flex, flex + 1)
                                          if date.fromisoformat(depart) + timedelta(days=k) >= date.today()]
        results: list[dict[str, Any]] = []
        for day in days:
            shift = (date.fromisoformat(day) - date.fromisoformat(depart)).days
            rday = (date.fromisoformat(ret) + timedelta(days=shift)).isoformat() if ret else None
            q = build_query(origin, dest, day, rday, adults, cabin)
            key = f"{q}|{currency}"
            hit = self._cache.get(key)
            if hit and self.clock() - hit[0] < self.cache_seconds:
                res, seen_at, cached = hit[1], hit[0], True
            else:
                try:
                    res = await self._routes(origin, dest, day, rday, adults, cabin, currency, q)
                except Exception as exc:  # noqa: BLE001 - one failed day must not lose the others
                    res = {"url": GOOGLE.format(q=quote_plus(q), cur=currency), "status": "error", "rows": [], "error": str(exc)[:200]}
                seen_at, cached = self.clock(), False
                if res["status"] == "ok":
                    self._cache[key] = (seen_at, res)
            results.append({"depart": day, "return": rday, "query": q, "seen_at": seen_at, "cached": cached, **res})
        return self._report(origin, dest, depart, ret, adults, results, limit)

    async def _routes(self, origin: str, dest: str, day: str, rday: str | None, adults: int, cabin: str, currency: str,
                      q: str) -> dict[str, Any]:
        """Try each way of asking Google Flights until one shows fares; keep a note of every way that showed none.

        One-way searches came back "No results returned" on 26 Nov (GitHub's Windows machine) by both the exact and the
        sentence search, while return searches worked. So a one-way search now also tries: the exact search in the
        fast-flights form, a sentence worded the way people type it, and, last, the return search that works with
        the ticket type switched to "One way" on the page."""
        google = self.url_template == GOOGLE
        exact = tfs_url(origin, dest, day, rday, adults, cabin, currency) if google else None
        tries: list[tuple[str, str, str | None, bool]] = []  # (how, query, url, switch to one way)
        if exact:
            tries.append(("exact airports", q, exact, False))
        tries.append(("sentence", q, None, False))
        if not rday and google:
            if exact:
                tries.append(("exact airports, fast-flights form", q, tfs_plain_url(exact), False))
            tries.append(("sentence, as people type it", spoken_query(origin, dest, day, adults, cabin), None, False))
            back = (date.fromisoformat(day) + timedelta(days=7)).isoformat()
            rt = tfs_url(origin, dest, day, back, adults, cabin, currency)
            tries.append(("return search switched to one way", build_query(origin, dest, day, back, adults, cabin),
                          rt, True))
        missed: list[dict[str, Any]] = []
        res: dict[str, Any] = {}
        for how, query, url, switch in tries:
            res = await self._google(query, currency, url, switch_to_one_way=switch)
            res.setdefault("how", how)
            if res["status"] not in ("no_results", "unparsed"):
                break
            missed.append({"how": how, "url": res["url"], "status": res["status"], "page_said": res.get("page_said", "")[:160],
                           "aria_sample": (res.get("aria_sample") or [])[:3]})
        if missed and missed[-1]["url"] != res.get("url"):
            res["also_tried"] = missed
        elif len(missed) > 1:
            res["also_tried"] = missed[:-1]
        return res

    def _report(self, origin: str, dest: str, depart: str, ret: str | None, adults: int, results: list[dict[str, Any]],
                limit: int) -> ToolResult:
        links = check_links(origin, dest, depart, ret)
        lines: list[str] = []
        found = [r for r in results if r["rows"]]
        trip = f"return {ret}" if ret else "one way"
        lines.append(f"Flights {origin} to {dest}, {depart} ({trip}), {adults} adult{'s' if adults > 1 else ''}.")
        if len(results) > 1:
            lines.append("Cheapest by departure date:")
            for r in results:
                if r["rows"]:
                    best = min(r["rows"], key=lambda x: x["price"])
                    lines.append(f"- {r['depart']}: from {best['price']:,.0f} {best['currency']} ({best.get('airline', '?')}, "
                                 f"{'nonstop' if best.get('stops') == 0 else str(best.get('stops', '?')) + ' stop(s)'})")
                else:
                    lines.append(f"- {r['depart']}: no prices read ({r['status']})")
        main = next((r for r in results if r["depart"] == depart and r["rows"]), found[0] if found else None)
        if main:
            when = datetime.fromtimestamp(main["seen_at"]).strftime("%H:%M on %d %b")
            lines.append(f"Options seen on Google Flights at {when}{' (from a search made earlier, still fresh)' if main['cached'] else ''}:")
            for i, f in enumerate(sorted(main["rows"], key=lambda x: x["price"])[:limit], 1):
                stops = "nonstop" if f.get("stops") == 0 else f"{f.get('stops', '?')} stop{'s' if f.get('stops', 0) != 1 else ''}"
                via = f" via {', '.join(f['layovers'])}" if f.get("layovers") else ""
                lines.append(f"{i}. {f['price']:,.0f} {f['currency']}{' ' + f['trip'] if f.get('trip') else ''}: {f.get('airline', 'airline not shown')}, "
                             f"{stops}{via}. Leaves {f.get('depart_time', '?')} {f.get('depart_day', '')}, arrives "
                             f"{f.get('arrive_time', '?')} {f.get('arrive_day', '')}, {f.get('duration', 'duration not shown')}.")
            lines.append(f"Source: {main['url']}")
            if main.get("also_tried"):
                lines.append(f"(Found by the {main.get('how')}; {len(main['also_tried'])} other way(s) of asking showed no fares.)")
            lines.append("These are prices shown on Google Flights at that moment, not a booking or a hold: the final price, "
                         "seats and fare rules are only confirmed at checkout on the airline or agency site. Baggage "
                         "allowances aren't in the result list, so check the fare details before choosing.")
        else:
            why = {"blocked": "Google asked for a robot check or a consent page, so Atlas could not read prices",
                   "no_results": "Google Flights showed no results for that search (the route or dates may not be served)",
                   "unparsed": "Google Flights answered, but in a layout Atlas couldn't read",
                   "error": "the search page couldn't be opened"}.get(results[0]["status"] if results else "error", "no prices were found")
            lines.append(f"No prices found: {why}. I haven't guessed any.")
            if not (re.fullmatch(r"[A-Za-z]{3}", origin.strip()) and re.fullmatch(r"[A-Za-z]{3}", dest.strip())):
                lines.append("Tip: try again with airport codes (for example JFK or EWR for New York, LHR or LGW for London); "
                             "Atlas then sends Google Flights the exact airports.")
            errs = [r.get("error") for r in results if r.get("error")]
            if errs:
                lines.append(f"Error: {errs[0]}")
        lines.append("Check or compare by hand (search links only, nothing is booked): " + "; ".join(f"{k}: {v}" for k, v in links.items()))
        data = {"results": [{k: v for k, v in r.items() if k != "raw"} for r in results], "links": links,
                "url": (main or (results[0] if results else {})).get("url"), "title": f"Google Flights: {origin} to {dest}",
                "verified": bool(main)}
        return ToolResult(bool(main), "\n".join(lines), data)


def build_travel_tools(browser: Any) -> dict[str, Tool]:
    fs = FlightSearch(browser)
    return {
        "flight_search": Tool(
            "flight_search",
            "Find real flight options and prices for a route and dates (reads Google Flights live in Atlas's browser). "
            "Gives airline, times, stops, duration, price, the source link and when it was seen. Use airport codes or "
            "city names. flexible_days (0-3) also checks that many days either side. It never books or pays.",
            _obj({"origin": {"type": "string", "description": "city or airport code, e.g. POS or Port of Spain"},
                  "destination": {"type": "string"},
                  "depart_date": {"type": "string", "description": "YYYY-MM-DD"},
                  "return_date": {"type": "string", "description": "YYYY-MM-DD; leave out for one way"},
                  "adults": {"type": "integer"}, "cabin": {"type": "string", "enum": ["economy", "premium_economy", "business", "first"]},
                  "currency": {"type": "string", "description": "3-letter code, default USD"},
                  "flexible_days": {"type": "integer"}, "max_results": {"type": "integer"}},
                 ["origin", "destination", "depart_date"]),
            lambda a: Risk.READ, fs.search, "travel"),
    }
