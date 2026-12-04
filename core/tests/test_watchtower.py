"""Watchtower. SIMULATED web pages (httpx MockTransport serving HTML that the test changes); real reader, real
SQLite, real change detection and alert rules."""

from __future__ import annotations

import pytest
import httpx

from atlas_core.db import Database
from atlas_core.tools import ToolError, ToolResult
from atlas_core.tools.reading import Reader
from atlas_core.watchtower import Watchtower, build_watch_tools, find_price


class Site:
    def __init__(self):
        self.pages = {}
        self.down = False

    def handle(self, req):
        if self.down:
            return httpx.Response(503, text="down")
        return httpx.Response(200, headers={"content-type": "text/html"}, text=self.pages[req.url.path])


class Clock:
    t = 1_800_000_000.0

    def __call__(self):
        return self.t


def _wt(tmp_path, site, flights=None):
    notes = []
    clock = Clock()
    wt = Watchtower(Database(tmp_path / "a.db"), Reader(httpx.MockTransport(site.handle), check_host=False), flights,
                    notify=notes.append, clock=clock)
    return wt, notes, clock


def _shop(price, extra=""):
    return (f"<html><head><title>Sony WH-1000XM6</title></head><body><h1>Sony WH-1000XM6 headphones</h1>"
            f"<p>Free delivery on orders over $35.</p><p>Sony WH-1000XM6 wireless headphones. Price: ${price}. {extra}</p></body></html>")


def test_find_price_prefers_the_product_mentioned():
    text = "Free delivery on orders over $35. Sony WH-1000XM6 wireless headphones. Price: $399.99. Accessories from $9."
    assert find_price(text, "Sony WH-1000XM6 headphones")[0] == 399.99
    assert find_price("Fare from 1,240 USD round trip")[0] == 1240
    assert find_price("no prices here") is None


@pytest.mark.asyncio
async def test_price_watch_alerts_once_on_a_real_drop_and_at_the_target(tmp_path):
    site = Site()
    site.pages["/p"] = _shop("399.99")
    wt, notes, clock = _wt(tmp_path, site)
    tools = build_watch_tools(wt)
    r = await tools["watch_add"].run({"kind": "price", "url": "https://shop.example/p", "about": "Sony WH-1000XM6 headphones",
                                      "every_hours": 6, "target_price": 350})
    assert r.ok and "First look" in r.output and "399.99" in r.output and notes == []
    w = wt.all()[0]
    site.pages["/p"] = _shop("399.50")  # 0.1%: not worth an alert
    assert (await wt.check(w))["changed"] is False and notes == []
    site.pages["/p"] = _shop("379.00")
    res = await wt.check(w)
    assert res["changed"] and "Down 5.1%" in notes[-1]["text"] and "https://shop.example/p" in notes[-1]["text"]
    assert (await wt.check(w))["changed"] is False and len(notes) == 1  # the same price is never announced twice
    site.pages["/p"] = _shop("349.00")
    await wt.check(w)
    assert "at or below your target of 350.00" in notes[-1]["text"] and len(notes) == 2


@pytest.mark.asyncio
async def test_page_watch_ignores_a_clock_but_reports_new_text(tmp_path):
    site = Site()
    body = "<html><body><h1>Visa office notices</h1><p>Updated 10:42 AM.</p><p>Appointments are fully booked for December.</p>" \
           "<p>Bring two passport photos and the printed form.</p></body></html>"
    site.pages["/n"] = body
    wt, notes, clock = _wt(tmp_path, site)
    w = wt.add({"kind": "page", "url": "https://gov.example/n", "about": "appointments"})
    await wt.check(w)
    site.pages["/n"] = body.replace("10:42 AM", "11:17 AM")
    assert (await wt.check(w))["changed"] is False
    site.pages["/n"] = body.replace("fully booked for December", "open again from 3 January. Book online now")
    res = await wt.check(w)
    assert res["changed"] and "open again from 3 January" in notes[-1]["text"]


@pytest.mark.asyncio
async def test_failures_are_reported_once_and_the_schedule_and_pause_hold(tmp_path):
    site = Site()
    site.pages["/p"] = _shop("100")
    wt, notes, clock = _wt(tmp_path, site)
    w = wt.add({"kind": "price", "url": "https://shop.example/p", "every_hours": 2})
    assert [x["id"] for x in wt.due()] == [w["id"]]
    await wt.check(w)
    assert wt.due() == []
    clock.t += 2 * 3600
    assert len(wt.due()) == 1
    site.down = True
    for _ in range(5):
        assert (await wt.check(w)).get("error")
    assert len(notes) == 1 and "failed 3 times in a row" in notes[0]["text"]
    wt.pause(w["id"])
    clock.t += 10 * 3600
    assert wt.due() == []
    with pytest.raises(ToolError):
        wt.add({"kind": "page", "url": "not a url"})


@pytest.mark.asyncio
async def test_flight_fare_watch_uses_the_cheapest_fare(tmp_path):
    fares = [412.0]

    class Flights:
        async def search(self, a):
            rows = [{"price": p, "currency": "USD", "airline": "Caribbean Airlines"} for p in fares]
            return ToolResult(True, "ok", {"results": [{"rows": rows}], "url": "https://www.google.com/travel/flights?q=x"})

    wt, notes, clock = _wt(tmp_path, Site(), Flights())
    w = wt.add({"kind": "flight", "origin": "POS", "destination": "MIA", "depart_date": "2027-01-10"})
    await wt.check(w)
    fares[:] = [389.0, 455.0]
    await wt.check(w)
    assert "Down 5.6%: 412.00 to 389.00" in notes[-1]["text"] and "google.com/travel/flights" in notes[-1]["text"]
