"""Shopping lists, birthdays, money log, habits, study cards, headlines and the evening wrap-up."""

from __future__ import annotations

import datetime as dt

import httpx
import pytest

from atlas_core.db import Database
from atlas_core.toolpick import groups_for
from atlas_core.tools import ToolError
from atlas_core.tools.life import Life, build_life_tools, days_until, parse_birthday, parse_feed

DAY = 86400.0
T0 = dt.datetime(2026, 11, 26, 18, 0).timestamp()

RSS = """<?xml version="1.0"?><rss><channel><title>World</title>
<item><title>Storm reaches the coast</title><link>https://example.com/a</link><pubDate>Thu, 26 Nov 2026</pubDate></item>
<item><title>Talks resume</title><link>https://example.com/b</link></item></channel></rss>"""


class Clock:
    def __init__(self, t: float):
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def life(tmp_path):
    clock = Clock(T0)
    lf = Life(Database(tmp_path / "a.db"), ["https://feeds.example.com/world.xml"],
              transport=httpx.MockTransport(lambda r: httpx.Response(200, text=RSS)), clock=clock)
    lf.tick = clock  # type: ignore[attr-defined]
    return lf


@pytest.mark.asyncio
async def test_shopping_list(life):
    tools = build_life_tools(life)
    out = await tools["list_add"].run({"items": ["2 milk", "bread", "Bread"]})
    assert "2 milk" in out.output and len(out.data["added"]) == 2
    assert (await tools["list_add"].run({"items": ["milk"]})).data["added"] == []  # already on it
    await tools["list_add"].run({"items": ["nails"], "list": "Hardware"})
    show = await tools["list_show"].run({})
    assert "bread" in show.output and "Other lists: hardware" in show.output
    assert (await tools["list_check"].run({"which": "milk"})).ok
    assert [r["text"] for r in life.list_items()] == ["bread"]


def test_birthday_dates():
    assert parse_birthday("March 4") == (3, 4, None)
    assert parse_birthday("4 march 1962") == (3, 4, 1962)
    assert parse_birthday("1990-12-01") == (12, 1, 1990)
    with pytest.raises(ToolError):
        parse_birthday("February 30")
    assert days_until(11, 27, dt.date(2026, 11, 26)) == 1
    assert days_until(11, 25, dt.date(2026, 11, 26)) == 364
    assert days_until(2, 29, dt.date(2027, 2, 1)) == 27  # no 29th in 2027: counted on the 28th


@pytest.mark.asyncio
async def test_birthdays_upcoming(life):
    tools = build_life_tools(life)
    await tools["birthday_save"].run({"name": "Mom", "date": "November 27 1962"})
    await tools["birthday_save"].run({"name": "Kevin", "date": "January 5"})
    out = await tools["birthdays"].run({"within_days": 10})
    assert "Mom: tomorrow, turning 64" in out.output and "Kevin" not in out.output


@pytest.mark.asyncio
async def test_money_log_and_summary(life):
    tools = build_life_tools(life)
    await tools["money_add"].run({"amount": 120, "category": "Groceries"})
    await tools["money_add"].run({"amount": 30.5, "category": "transport"})
    await tools["money_add"].run({"amount": 1000, "category": "salary", "kind": "earned"})
    await tools["money_add"].run({"amount": 10, "category": "coffee", "currency": "usd"})
    out = await tools["money_summary"].run({})
    assert "TTD: spent 150.50, earned 1,000.00" in out.output and "groceries: 120.00" in out.output and "USD" in out.output
    assert "doesn't read your bank" in out.output
    with pytest.raises(ToolError):
        await tools["money_add"].run({"amount": 0, "category": "x"})


@pytest.mark.asyncio
async def test_habit_streaks(life):
    tools = build_life_tools(life)
    for back in (2, 1, 0):
        life.habit_done("walked", (dt.date.fromtimestamp(T0) - dt.timedelta(days=back)).isoformat())
    out = await tools["habit_done"].run({"habit": "Walked"})
    assert "Streak: 3 days" in out.output
    life.habit_done("read", (dt.date.fromtimestamp(T0) - dt.timedelta(days=1)).isoformat())
    h = {x["habit"]: x for x in life.habits()}
    assert h["read"]["streak"] == 1 and not h["read"]["done_today"] and h["walked"]["done_today"]


@pytest.mark.asyncio
async def test_study_cards_come_back_on_schedule(life):
    tools = build_life_tools(life)
    await tools["study_add"].run({"deck": "Spanish", "cards": [{"front": "dog", "back": "perro"}, {"front": "cat", "back": "gato"}]})
    nxt = await tools["study_next"].run({"deck": "spanish"})
    cid = nxt.data["card"]["id"]
    assert "perro" in nxt.output or "gato" in nxt.output
    await tools["study_grade"].run({"id": cid, "knew_it": True})
    other = (await tools["study_next"].run({})).data["card"]
    assert other["id"] != cid
    missed = await tools["study_grade"].run({"id": other["id"], "knew_it": False})
    assert "10 minutes" in missed.output
    assert (await tools["study_next"].run({})).data["card"] is None
    life.tick.t += DAY + 1
    assert (await tools["study_next"].run({})).data["card"]["id"] in (cid, other["id"])


@pytest.mark.asyncio
async def test_headlines_and_honest_failure(life, tmp_path):
    assert parse_feed(RSS)[0]["title"] == "Storm reaches the coast"
    out = await build_life_tools(life)["news_headlines"].run({})
    assert out.ok and "Storm reaches the coast (feeds.example.com)" in out.output
    broken = Life(Database(tmp_path / "b.db"), ["https://x.example.com/rss"], transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    out = await build_life_tools(broken)["news_headlines"].run({})
    assert not out.ok and "Don't make up headlines" in out.output


@pytest.mark.asyncio
async def test_wrap_up(life):
    life.money_add(45, "lunch")
    life.habit_done("walked")
    life.birthday_save("Mom", "November 27")
    out = await build_life_tools(life)["daily_wrap_up"].run({})
    assert "45.00 TTD" in out.output and "Habits done: walked" in out.output and "Birthdays tomorrow: Mom" in out.output


@pytest.mark.parametrize("text,group", [
    ("add milk to the shopping list", "lists"), ("I spent 50 TTD on gas", "money"), ("I walked today", "habits"),
    ("quiz me on Spanish", "learning"), ("when is Mom's birthday", "personal"), ("what's in the news", "daily"),
])
def test_requests_reach_the_new_tools(text, group):
    assert group in groups_for(text)


@pytest.mark.asyncio
async def test_briefing_includes_weather_birthdays_and_headlines(life):
    from types import SimpleNamespace
    from atlas_core.briefing import Briefing

    async def fake_weather(place):
        return {"place": "Port of Spain, Trinidad and Tobago", "now": {"sky": "partly cloudy", "temp_c": 29},
                "days": [{"date": "2026-11-26", "sky": "rain showers", "low_c": 24, "high_c": 31, "rain_chance": 60}]}
    life.birthday_save("Mom", "November 28")
    b = Briefing.__new__(Briefing)
    b.s, b.life, b.weather = SimpleNamespace(home_city="Port of Spain"), life, fake_weather
    g = {"since": T0 - 3600, "mail_note": "Email is not set up.", "emails": [], "agenda": {"events": [], "todos": []}, "runs": [],
         "pending_approvals": 0, "weather": await fake_weather("x"), "birthdays": life.birthdays_upcoming(7),
         "headlines": (await life.headlines(3))["headlines"]}
    text = b.material(g)
    assert "Weather in Port of Spain" in text and "rain 60%" in text
    assert "Mom: in 2 days" in text and "Storm reaches the coast" in text
