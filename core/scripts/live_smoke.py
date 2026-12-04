"""REAL web checks, no AI key needed: run on GitHub's Windows machine (or the person's own computer).

    python core/scripts/live_smoke.py [report.md]

Each check uses Atlas's own tool code against the live internet and prints what came back. Nothing is booked, bought
or sent. A failure is reported as a failure; nothing here retries until it looks good.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from atlas_core.browser import BrowserManager  # noqa: E402
from atlas_core.config import Settings  # noqa: E402
from atlas_core.tools.finance import build_finance_tools  # noqa: E402
from atlas_core.tools.reading import build_reading_tools  # noqa: E402
from atlas_core.tools.travel import FlightSearch  # noqa: E402


async def check(name: str, coro) -> dict:
    t = time.monotonic()
    try:
        res = await coro
        ok, out, data = res.ok, res.output, res.data
        err = None
    except Exception as exc:  # noqa: BLE001 - every failure is reported, none hidden
        ok, out, data, err = False, "", {}, f"{type(exc).__name__}: {exc}"
    return {"check": name, "ok": ok, "seconds": round(time.monotonic() - t, 1), "output": (out or "")[:1800],
            "error": err, "url": (data or {}).get("url"),
            "page_said": [r.get("page_said") for r in (data or {}).get("results", []) if r.get("page_said")],
            "aria_sample": [r.get("aria_sample") for r in (data or {}).get("results", []) if r.get("aria_sample")]}


async def main() -> int:
    # A Windows console uses a legacy code page; the report has characters it cannot show (narrow spaces in dates).
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    d = Path(tempfile.mkdtemp())
    os.environ.setdefault("ASSISTANT_DATA_DIR", str(d / "data"))
    os.environ.setdefault("ASSISTANT_WORKSPACE", str(d / "ws"))
    s = Settings.from_env()
    bm = BrowserManager(s, headless=True)
    day = (date.today() + timedelta(days=30)).isoformat()
    back = (date.today() + timedelta(days=37)).isoformat()
    fin = build_finance_tools()
    read = build_reading_tools()
    results = []
    try:
        fs = FlightSearch(bm)
        results.append(await check(f"flight_search POS to MIA {day} return {back} (Google Flights)",
                                   fs.search({"origin": "POS", "destination": "MIA", "depart_date": day, "return_date": back})))
        results.append(await check(f"flight_search New York to London {day} one way",
                                   fs.search({"origin": "New York", "destination": "London", "depart_date": day})))
        results.append(await check(f"flight_search JFK to LHR {day} one way (airport codes)",
                                   fs.search({"origin": "JFK", "destination": "LHR", "depart_date": day})))
        # One-way searches came back empty on GitHub's machine while POS-MIA return worked: compare like with like.
        results.append(await check(f"flight_search JFK to LHR {day} return {back} (airport codes)",
                                   fs.search({"origin": "JFK", "destination": "LHR", "depart_date": day, "return_date": back})))
        results.append(await check(f"flight_search POS to MIA {day} one way",
                                   fs.search({"origin": "POS", "destination": "MIA", "depart_date": day})))
        results.append(await check("stock_quote AAPL", fin["stock_quote"].run({"symbols": ["AAPL"]})))
        results.append(await check("read_link Wikipedia: Scarlet ibis",
                                   read["read_link"].run({"url": "https://en.wikipedia.org/wiki/Scarlet_ibis"})))
        async def wiki_in_browser():
            from atlas_core.tools import ToolResult
            opened = await bm.open("https://en.wikipedia.org/wiki/Scarlet_ibis", session="smoke", new_tab=True)
            page = await bm.read(opened["tab"], mode="text", max_chars=3000)
            text = str(page.get("content") or page.get("text") or page)
            return ToolResult("ibis" in text.lower(), text[:600], {"url": opened.get("url")})
        results.append(await check("Wikipedia: Scarlet ibis in Atlas's browser (the fallback read_link now suggests)", wiki_in_browser()))
        from atlas_core.engine import _browser_search
        from atlas_core.spider import Spider, build_spider_tools

        spider = build_spider_tools(Spider(browser_search=_browser_search(bm)))["web_research"]
        for q in ("What is the national bird of Trinidad and Tobago?", "How long is the ferry from Port of Spain to Tobago?",
                  "Who won the most recent Formula 1 world championship?"):
            results.append(await check(f"web_research: {q}", spider.run({"question": q})))
    finally:
        await bm.close()
    lines = ["## Atlas live web checks (REAL internet, GitHub Windows runner)", ""]
    for r in results:
        lines.append(f"### {'PASS' if r['ok'] else 'FAIL'}: {r['check']} ({r['seconds']} s)")
        if r["error"]:
            lines.append(f"Error: `{r['error']}`")
        lines.append("```\n" + r["output"] + "\n```")
    report = "\n".join(lines)
    print(report)
    print(json.dumps([{k: v for k, v in r.items() if k != "output"} for r in results], indent=1))
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
