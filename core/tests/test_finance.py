"""Stock quotes: every price carries its source, time and live / delayed / closed status; no source means unavailable."""

from __future__ import annotations

import json

import httpx
import pytest

from atlas_core.tools.finance import Quotes, build_finance_tools, freshness
from atlas_core.toolpick import groups_for

NOW = 1_795_000_000.0
OPEN = {"start": NOW - 3600, "end": NOW + 3600}


def yahoo(price_time: float, period=OPEN, sym="AAPL"):
    return {"chart": {"result": [{"meta": {"symbol": sym, "longName": "Apple Inc.", "currency": "USD", "regularMarketPrice": 231.5,
                                            "regularMarketTime": price_time, "chartPreviousClose": 229.0, "fullExchangeName": "NasdaqGS",
                                            "currentTradingPeriod": {"regular": period}}}]}}


def transport(handler):
    seen = []

    def h(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        return handler(req)
    t = httpx.MockTransport(h)
    t.seen = seen  # type: ignore[attr-defined]
    return t


@pytest.mark.asyncio
async def test_live_quote_from_yahoo_with_known_name():
    t = transport(lambda r: httpx.Response(200, json=yahoo(NOW - 30)))
    q = await Quotes(t, clock=lambda: NOW).quote("Apple")
    assert q["symbol"] == "AAPL" and q["status"] == "live" and q["price"] == 231.5
    assert q["change"] == 2.5 and q["change_pct"] == 1.09
    assert not any("search" in u for u in t.seen)  # "Apple" is known, no search needed


@pytest.mark.asyncio
async def test_delayed_and_closed_are_labelled():
    q = await Quotes(transport(lambda r: httpx.Response(200, json=yahoo(NOW - 900))), clock=lambda: NOW).quote("AAPL")
    assert q["status"] == "delayed" and "15 min" in q["freshness"]
    closed = {"start": NOW - 90000, "end": NOW - 60000}
    q = await Quotes(transport(lambda r: httpx.Response(200, json=yahoo(NOW - 60000, closed))), clock=lambda: NOW).quote("AAPL")
    assert q["status"] == "closed" and "last price" in q["freshness"]


@pytest.mark.asyncio
async def test_search_resolves_unknown_names():
    def h(r):
        if "search" in str(r.url):
            return httpx.Response(200, json={"quotes": [{"symbol": "SHOP"}]})
        return httpx.Response(200, json=yahoo(NOW - 10, sym="SHOP"))
    q = await Quotes(transport(h), clock=lambda: NOW).quote("shopify")
    assert q["symbol"] == "SHOP"


@pytest.mark.asyncio
async def test_falls_back_to_stooq_then_unavailable():
    def h(r):
        if "yahoo" in str(r.url):
            return httpx.Response(429, text="Too Many Requests")
        return httpx.Response(200, text="Symbol,Date,Time,Open,High,Low,Close,Volume\nAAPL.US,2026-11-25,22:00:00,230,232,229,231.1,100\n")
    q = await Quotes(transport(h), clock=lambda: NOW).quote("AAPL")
    assert q["source"] == "Stooq" and q["status"] == "delayed" and q["price"] == 231.1

    t = transport(lambda r: httpx.Response(503))
    tools = build_finance_tools(Quotes(t, clock=lambda: NOW))
    out = await tools["stock_quote"].run({"symbols": ["AAPL"]})
    assert not out.ok and "unavailable" in out.output and "Don't guess" in out.output


@pytest.mark.asyncio
async def test_tool_output_names_status_and_source():
    tools = build_finance_tools(Quotes(transport(lambda r: httpx.Response(200, json=yahoo(NOW - 5))), clock=lambda: NOW))
    out = await tools["stock_quote"].run({"symbols": ["Apple"]})
    assert out.ok and "Status: LIVE" in out.output and "Yahoo Finance" in out.output and "finance.yahoo.com/quote/AAPL" in out.output
    json.dumps(out.data)


def test_freshness_boundaries():
    assert freshness(NOW - 120, NOW - 10, NOW + 10, NOW)[0] == "live"
    assert freshness(NOW - 121, NOW - 10, NOW + 10, NOW)[0] == "delayed"
    assert freshness(NOW - 5, None, None, NOW)[0] == "closed"


def test_finance_group_is_offered():
    assert "finance" in groups_for("what's Apple stock doing")
    assert "finance" in groups_for("price of bitcoin")
