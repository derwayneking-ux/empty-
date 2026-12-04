"""Stock, fund, index and currency quotes, always with their source, time and freshness.

Free sources only, no key:
- Yahoo Finance's public chart endpoint (unofficial: it can change or refuse without notice).
- Stooq's CSV quotes as the fallback (delayed).

Every quote says whether it is live, delayed or the last close, and when the price was set. If no source
answers, Atlas says the price is unavailable instead of guessing one.
"""

from __future__ import annotations

import csv
import io
import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from ..security import Risk
from . import Tool, ToolError, ToolResult, _obj

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
LIVE_SECONDS = 120  # a price set within two minutes during trading hours counts as live

# Names people say for common symbols, so "Apple" doesn't need a search.
KNOWN = {
    "apple": "AAPL", "microsoft": "MSFT", "nvidia": "NVDA", "google": "GOOGL", "alphabet": "GOOGL", "amazon": "AMZN",
    "meta": "META", "facebook": "META", "tesla": "TSLA", "netflix": "NFLX", "amd": "AMD", "intel": "INTC",
    "s&p 500": "^GSPC", "s&p": "^GSPC", "dow": "^DJI", "dow jones": "^DJI", "nasdaq": "^IXIC",
    "bitcoin": "BTC-USD", "ethereum": "ETH-USD", "gold": "GC=F", "oil": "CL=F",
}
SYMBOL = re.compile(r"^[\^A-Za-z0-9.=\-]{1,15}$")


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def freshness(price_time: float, open_start: float | None, open_end: float | None, now: float) -> tuple[str, str]:
    """('live' | 'delayed' | 'closed', a plain description)."""
    trading = open_start is not None and open_end is not None and open_start <= now <= open_end
    age = max(0, now - price_time)
    if trading and age <= LIVE_SECONDS:
        return "live", f"live, set at {_when(price_time)}"
    if trading:
        return "delayed", f"delayed by about {round(age / 60)} min, set at {_when(price_time)}"
    return "closed", f"market closed; last price set at {_when(price_time)}"


class Quotes:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, clock: Any = time.time):
        self.transport = transport
        self.clock = clock

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(10), transport=self.transport, headers={"user-agent": UA}, follow_redirects=True)

    async def symbol_for(self, c: httpx.AsyncClient, name: str) -> str:
        n = name.strip()
        if n.lower() in KNOWN:
            return KNOWN[n.lower()]
        if SYMBOL.match(n) and (n.isupper() or any(ch in n for ch in "^=.-")):
            return n.upper()
        r = await c.get("https://query2.finance.yahoo.com/v1/finance/search", params={"q": n, "quotesCount": 5, "newsCount": 0})
        r.raise_for_status()
        quotes = [q for q in (r.json().get("quotes") or []) if q.get("symbol")]
        if not quotes:
            raise ToolError(f"I couldn't find a stock or fund called {n!r}. Try its ticker symbol, like AAPL.")
        return quotes[0]["symbol"]

    async def quote(self, name: str) -> dict[str, Any]:
        async with self._client() as c:
            try:
                sym = await self.symbol_for(c, name)
            except httpx.HTTPError as exc:
                if not SYMBOL.match(name.strip()):
                    raise ToolError("The symbol search didn't answer, so I can't look that name up. Try its ticker symbol.") from exc
                sym = name.strip().upper()
            errors = []
            for source in (self._yahoo, self._stooq):
                try:
                    q = await source(c, sym)
                    if q:
                        return q
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
                    errors.append(f"{source.__name__.strip('_')}: {type(exc).__name__}")
        return {"symbol": sym, "status": "unavailable", "note": "No source answered (" + "; ".join(errors or ["no data"]) + ")."}

    async def _yahoo(self, c: httpx.AsyncClient, sym: str) -> dict[str, Any] | None:
        r = await c.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}", params={"range": "1d", "interval": "1m"})
        r.raise_for_status()
        res = (r.json().get("chart") or {}).get("result") or []
        if not res:
            return None
        m = res[0]["meta"]
        price, ts = m.get("regularMarketPrice"), m.get("regularMarketTime")
        if price is None or not ts:
            return None
        reg = (m.get("currentTradingPeriod") or {}).get("regular") or {}
        status, desc = freshness(float(ts), reg.get("start"), reg.get("end"), self.clock())
        prev = m.get("chartPreviousClose") or m.get("previousClose")
        out = {"symbol": m.get("symbol", sym), "name": m.get("longName") or m.get("shortName") or "", "price": float(price),
               "currency": m.get("currency", ""), "exchange": m.get("fullExchangeName") or m.get("exchangeName", ""),
               "time": float(ts), "status": status, "freshness": desc, "source": "Yahoo Finance (unofficial public data)",
               "link": f"https://finance.yahoo.com/quote/{sym}"}
        if prev:
            out["change"] = round(float(price) - float(prev), 4)
            out["change_pct"] = round((float(price) / float(prev) - 1) * 100, 2)
        return out

    async def _stooq(self, c: httpx.AsyncClient, sym: str) -> dict[str, Any] | None:
        s = sym.lower() if "." in sym or sym.startswith("^") else f"{sym.lower()}.us"
        r = await c.get("https://stooq.com/q/l/", params={"s": s, "f": "sd2t2ohlcv", "h": "", "e": "csv"})
        r.raise_for_status()
        rows = list(csv.DictReader(io.StringIO(r.text)))
        if not rows or rows[0].get("Close") in (None, "", "N/D"):
            return None
        row = rows[0]
        ts = datetime.strptime(f"{row['Date']} {row['Time']}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        return {"symbol": sym, "name": "", "price": float(row["Close"]), "currency": "", "exchange": "", "time": ts,
                "status": "delayed", "freshness": f"delayed (Stooq quotes are usually 15 minutes or more behind), set at {_when(ts)}",
                "source": "Stooq", "link": f"https://stooq.com/q/?s={s}"}


def describe(q: dict[str, Any]) -> str:
    if q["status"] == "unavailable":
        return f"{q['symbol']}: price unavailable right now. {q['note']} Don't guess a price."
    name = f"{q['name']} ({q['symbol']})" if q.get("name") else q["symbol"]
    line = f"{name}: {q['price']:,.2f} {q.get('currency', '')}".rstrip()
    if "change" in q:
        line += f", {q['change']:+,.2f} ({q['change_pct']:+.2f}%) since the previous close"
    return f"{line}. Status: {q['status'].upper()}, {q['freshness']}. Source: {q['source']} {q['link']}"


def build_finance_tools(quotes: Quotes | None = None) -> dict[str, Tool]:
    quotes = quotes or Quotes()

    async def stock_quote(a: dict[str, Any]) -> ToolResult:
        names = [n for n in (a.get("symbols") or [a.get("symbol") or ""]) if str(n).strip()][:5]
        if not names:
            raise ToolError("Which stock? Say a company name or ticker symbol.")
        qs = [await quotes.quote(str(n)) for n in names]
        text = "\n".join(describe(q) for q in qs)
        text += "\nAlways tell the user whether each price is live, delayed or the last close, and its source."
        return ToolResult(any(q["status"] != "unavailable" for q in qs), text, {"quotes": qs})

    return {"stock_quote": Tool(
        "stock_quote",
        "Current price of stocks, funds, indexes, crypto or commodities (e.g. 'Apple', 'NVDA', 'S&P 500', 'bitcoin'), "
        "with whether it is live, delayed or the last close, and the source.",
        _obj({"symbols": {"type": "array", "items": {"type": "string"}, "description": "Names or ticker symbols, up to 5"}}, ["symbols"]),
        lambda a: Risk.READ, stock_quote, "finance")}
