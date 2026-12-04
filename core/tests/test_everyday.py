import time

import httpx
import pytest

from atlas_core.db import Database
from atlas_core.tools.everyday import Timers, build_everyday_tools
from atlas_core.tools.personal import Personal


@pytest.fixture
def parts(tmp_path, settings):
    db = Database(tmp_path / "a.db")
    p = Personal(db, settings)
    t = Timers(p)
    return p, t, build_everyday_tools(t, settings)


async def test_timer_rings_once_on_time(parts):
    p, t, tools = parts
    r = await tools["timer_set"].run({"minutes": 5, "label": "Pasta"})
    assert r.ok and "5 minutes" in r.output
    assert "Pasta" in (await tools["timer_list"].run({})).output
    t.ring(time.time() + 200)
    assert not [n for n in p.due_reminders() if n.get("kind") == "timer"]  # not yet
    t.ring(time.time() + 301)
    due = [n for n in p.due_reminders() if n.get("kind") == "timer"]
    assert len(due) == 1 and "Pasta" in due[0]["text"]
    assert t.all() == [] and not p.due_reminders()


async def test_timer_cancel_and_limits(parts):
    _, t, tools = parts
    await tools["timer_set"].run({"seconds": 30, "label": "tea"})
    assert (await tools["timer_cancel"].run({"which": "tea"})).ok and t.all() == []
    with pytest.raises(Exception):
        await tools["timer_set"].run({"hours": 30})


async def test_weather_reads_open_meteo(parts, monkeypatch):
    _, _, tools = parts

    def handler(req: httpx.Request) -> httpx.Response:
        if "geocoding" in req.url.host:
            assert req.url.params["name"] == "Port of Spain"
            return httpx.Response(200, json={"results": [{"name": "Port of Spain", "country": "Trinidad and Tobago", "latitude": 10.66, "longitude": -61.5}]})
        return httpx.Response(200, json={"current": {"temperature_2m": 30.1, "apparent_temperature": 34, "relative_humidity_2m": 70, "weather_code": 2, "wind_speed_10m": 12},
                                         "daily": {"time": ["2026-11-25"], "temperature_2m_max": [31], "temperature_2m_min": [24], "precipitation_probability_max": [40], "weather_code": [80]}})

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    r = await tools["weather"].run({"place": "Port of Spain"})
    assert "Trinidad" in r.output and "partly cloudy" in r.output and "rain showers" in r.output
