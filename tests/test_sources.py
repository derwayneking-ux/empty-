"""Atlas's outside sources and their backups, against a stand-in internet (the live check is tests/sources_check.py)."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from atlas import sources
from atlas.security import Risk, needs_approval
from atlas.tools import ToolError

GEO = {"results": [{"name": "London", "admin1": "England", "country": "United Kingdom", "latitude": 51.5, "longitude": -0.12}]}
FORECAST = {"current": {"temperature_2m": 7.2, "apparent_temperature": 4.9, "weather_code": 61, "wind_speed_10m": 18.0},
            "daily": {"time": ["2026-12-06", "2026-12-07"], "weather_code": [61, 2], "temperature_2m_max": [9.1, 8.0],
                      "temperature_2m_min": [4.0, 3.2], "precipitation_probability_max": [80, 10]}}
MET = {"properties": {"timeseries": [
    {"time": "2026-12-06T10:00:00Z", "data": {"instant": {"details": {"air_temperature": 6.5, "wind_speed": 5.0}},
                                               "next_1_hours": {"summary": {"symbol_code": "lightrain"}}}},
    {"time": "2026-12-06T16:00:00Z", "data": {"instant": {"details": {"air_temperature": 8.5, "wind_speed": 4.0}}}}]}}
RSS = """<?xml version="1.0"?><rss><channel><title>BBC</title>
<item><title><![CDATA[Big story &amp; more]]></title><link>https://www.bbc.co.uk/news/1</link><pubDate>Sun, 06 Dec 2026</pubDate></item>
<item><title>Second</title><link>https://www.bbc.co.uk/news/2</link></item>
<item><title>Not safe</title><link>http://example.org/3</link></item></channel></rss>"""


def internet(routes: dict[str, object], seen: list[str] | None = None):
    """routes: host (+ path prefix) -> a JSON-able answer, a text answer, or an HTTP status number."""
    def handler(req: httpx.Request) -> httpx.Response:
        key = req.url.host + req.url.path
        if seen is not None:
            seen.append(key)
        for prefix, answer in sorted(routes.items(), key=lambda kv: -len(kv[0])):
            if key.startswith(prefix):
                if isinstance(answer, int):
                    return httpx.Response(answer, text="no")
                if isinstance(answer, str):
                    return httpx.Response(200, text=answer)
                return httpx.Response(200, json=answer)
        return httpx.Response(404, text="nothing here")
    return handler


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))  # lookups are also kept in the offline library
    sources.forget()
    yield


def use(monkeypatch, routes, seen=None):
    monkeypatch.setattr(sources, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(internet(routes, seen))))


def test_the_first_source_that_answers_wins_and_a_failed_one_rests(monkeypatch):
    calls = []

    async def bad(client, **q):
        calls.append("bad")
        raise httpx.ConnectError("down")

    async def good(client, **q):
        calls.append("good")
        return q["x"] * 2

    chain = [sources.Source("First", bad), sources.Source("Backup", good)]
    assert asyncio.run(sources.first_answer(chain, x=21)) == (42, "Backup")
    assert asyncio.run(sources.first_answer(chain, x=1)) == (2, "Backup")
    assert calls == ["bad", "good", "good"]  # the failed source rested: not asked again at once
    with pytest.raises(ToolError, match=r"No source answered \(First: did not answer \(ConnectError\)"):
        asyncio.run(sources.first_answer([chain[0]], x=1))


def test_weather_with_its_backups(monkeypatch):
    seen = []
    use(monkeypatch, {"geocoding-api.open-meteo.com": GEO, "api.open-meteo.com/v1/forecast": FORECAST}, seen)
    text = asyncio.run(sources.weather("London"))
    assert text.startswith("Weather in London, England, United Kingdom: 7.2°C (feels like 4.9°C), light rain, wind 18 km/h.")
    assert "- Sun 06 Dec: 4 to 9.1°C, light rain, 80% chance of rain" in text
    assert text.endswith("(Weather from Open-Meteo; place found by Open-Meteo geocoding.)")
    # Open-Meteo is down: the place comes from OpenStreetMap, the weather from MET Norway
    sources.forget()
    use(monkeypatch, {"geocoding-api.open-meteo.com": 503, "api.open-meteo.com": 503,
                      "nominatim.openstreetmap.org": [{"display_name": "London, England", "lat": "51.5", "lon": "-0.12"}],
                      "api.met.no": MET})
    text = asyncio.run(sources.weather("London"))
    assert text.startswith("Weather in London, England: 6.5°C, light rain, wind 18 km/h.")
    assert "(Weather from MET Norway (yr.no); place found by OpenStreetMap Nominatim.)" in text
    with pytest.raises(ToolError, match="Which place"):
        asyncio.run(sources.weather("  "))


def test_currency_with_its_backups(monkeypatch):
    use(monkeypatch, {"api.frankfurter.dev": 500, "api.frankfurter.app": {"rates": {"EUR": 0.92}, "date": "2026-12-04"}})
    text = asyncio.run(sources.convert(100, "dollars", "euros"))
    assert text.startswith("100.00 USD is 92.00 EUR (1 USD = 0.9200 EUR, rate of 2026-12-04, from Frankfurter (second address))")
    assert "banks and card providers add their own margin" in text
    assert asyncio.run(sources.convert(5, "GBP", "pound")) == "5.00 GBP is 5.00 GBP."
    with pytest.raises(ToolError, match="not a currency"):
        asyncio.run(sources.convert(1, "bananas", "EUR"))
    with pytest.raises(ToolError, match="How much"):
        asyncio.run(sources.convert("lots", "USD", "EUR"))


def test_definitions_with_a_backup(monkeypatch):
    use(monkeypatch, {"en.wiktionary.org": 404, "api.dictionaryapi.dev": [
        {"meanings": [{"partOfSpeech": "noun", "definitions": [{"definition": "A happy accident."}]}]}]})
    text = asyncio.run(sources.define("Serendipity"))
    assert text == "serendipity:\n- (noun) A happy accident.\n(From Free Dictionary API.)"
    sources.forget()
    use(monkeypatch, {"en.wiktionary.org": {"en": [{"partOfSpeech": "Noun", "definitions": [
        {"definition": "The faculty of making <b>fortunate</b> discoveries by accident."}]}]}})
    assert "- (noun) The faculty of making fortunate discoveries by accident." in asyncio.run(sources.define("serendipity"))


def test_encyclopedia_with_a_backup(monkeypatch):
    use(monkeypatch, {"en.wikipedia.org/w/rest.php": {"pages": [{"key": "Ada_Lovelace"}]},
                      "en.wikipedia.org/api/rest_v1/page/summary": {
                          "title": "Ada Lovelace", "extract": "Ada Lovelace was an English mathematician.",
                          "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Ada_Lovelace"}}}})
    text = asyncio.run(sources.encyclopedia("ada lovelace"))
    assert text == ("Ada Lovelace: Ada Lovelace was an English mathematician.\n"
                    "Source: Wikipedia, https://en.wikipedia.org/wiki/Ada_Lovelace")
    sources.forget()
    use(monkeypatch, {"en.wikipedia.org": 503, "www.wikidata.org": {"search": [
        {"label": "Ada Lovelace", "description": "English mathematician (1815-1852)",
         "concepturi": "https://www.wikidata.org/entity/Q7259"}]}})
    assert asyncio.run(sources.encyclopedia("ada lovelace")).startswith("Ada Lovelace: English mathematician (1815-1852)")


def test_public_holidays_with_backups(monkeypatch):
    use(monkeypatch, {"date.nager.at": [{"date": "2026-12-25", "localName": "Christmas Day", "name": "Christmas Day"},
                                         {"date": "2026-01-01", "localName": "New Year's Day", "name": "New Year's Day"}]})
    text = asyncio.run(sources.holidays("United Kingdom", 2026))
    assert text.splitlines()[:3] == ["Public holidays in GB, 2026:", "- Thu 01 Jan: New Year's Day",
                                     "- Fri 25 Dec: Christmas Day" + (" (next)" if "(next)" in text else "")]
    sources.forget()
    use(monkeypatch, {"date.nager.at": 500, "openholidaysapi.org": [
        {"startDate": "2026-10-03", "name": [{"language": "DE", "text": "Tag der Deutschen Einheit"},
                                             {"language": "EN", "text": "German Unity Day"}]}]})
    assert "- Sat 03 Oct: German Unity Day" in asyncio.run(sources.holidays("germany", 2026))
    with pytest.raises(ToolError, match="Which country"):
        asyncio.run(sources.holidays("Atlantis", 2026))


def test_news_headlines_with_backups(monkeypatch):
    items = sources.parse_feed(RSS)
    assert items == [{"title": "Big story & more", "link": "https://www.bbc.co.uk/news/1", "date": "Sun, 06 Dec 2026"},
                     {"title": "Second", "link": "https://www.bbc.co.uk/news/2", "date": ""}]  # http links left out
    use(monkeypatch, {"feeds.bbci.co.uk": 403, "feeds.npr.org": RSS.replace("bbc.co.uk", "npr.org")})
    text = asyncio.run(sources.news("tech"))
    assert text.startswith("Headlines (technology), from NPR:\n- Big story & more (https://www.npr.org/news/1)")
    with pytest.raises(ToolError, match="Which kind of news"):
        asyncio.run(sources.news("gossip"))


def test_is_it_down(monkeypatch):
    use(monkeypatch, {"status.anthropic.com": {"status": {"indicator": "major", "description": "Partial System Outage"}}})
    text = asyncio.run(sources.service_status("Claude"))
    assert text.startswith("Anthropic (Claude): Partial System Outage. (Their status page reports a major problem.)")
    use(monkeypatch, {"groqstatus.com": {"status": {"indicator": "none", "description": "All Systems Operational"}}})
    assert asyncio.run(sources.service_status("groq")).startswith("Groq: All Systems Operational.\n")
    with pytest.raises(ToolError, match="Atlas can check"):
        asyncio.run(sources.service_status("myspace"))


def test_every_lookup_asks_first_and_says_what_it_does():
    from atlas.agent import explain

    tools = sources.build_source_tools()
    assert set(tools) == {"weather", "currency_convert", "word_define", "encyclopedia", "public_holidays",
                          "news_headlines", "service_status"}
    for name, t in tools.items():
        assert t.risk({}) is Risk.EXTERNAL and needs_approval(t.risk({})), name
        assert not explain(name, {}).startswith("Run "), name
    assert json.loads(json.dumps(tools["weather"].spec()))["parameters"]["required"] == ["place"]


def test_an_amount_written_out_is_read(monkeypatch):
    use(monkeypatch, {"api.frankfurter.dev": {"rates": {"EUR": 0.9}, "date": "2026-12-04"}})
    assert asyncio.run(sources.convert("100 US dollars", "USD", "EUR")).startswith("100.00 USD is 90.00 EUR")
    assert asyncio.run(sources.convert("$1,250.50", "USD", "EUR")).startswith("1,250.50 USD is 1,125.45 EUR")


def test_answers_are_reused_for_a_while_and_a_copy_helps_when_offline(monkeypatch):
    seen = []
    use(monkeypatch, {"api.frankfurter.dev": {"rates": {"EUR": 0.9}, "date": "2026-12-04"}}, seen)
    first = asyncio.run(sources.convert(100, "USD", "EUR"))
    assert asyncio.run(sources.convert(100, "USD", "EUR")) == first and len(seen) == 1  # not asked again
    asyncio.run(sources.convert(5, "USD", "EUR"))  # another question is asked
    assert len(seen) == 2
    # later, and offline: every source fails, so Atlas's copy is used and the answer says so
    clock = [sources.time.time() + 11 * 60]
    monkeypatch.setattr(sources.time, "time", lambda: clock[0])
    use(monkeypatch, {"api.frankfurter.dev": 503, "api.frankfurter.app": 503, "open.er-api.com": 503,
                      "cdn.jsdelivr.net": 503, "latest.currency-api.pages.dev": 503}, seen)
    text = asyncio.run(sources.convert(100, "USD", "EUR"))
    assert text.startswith("100.00 USD is 90.00 EUR") and "Atlas's copy from" in text and "no source answered just now" in text
    clock[0] += 25 * 3600  # a copy older than a day is not used
    sources._failed_at.clear()
    with pytest.raises(ToolError, match="No source answered"):
        asyncio.run(sources.convert(100, "USD", "EUR"))


def test_the_offline_library(monkeypatch):
    from atlas import library

    article = {"query": {"pages": {"1": {"title": "Steelpan", "extract":
               "The steelpan is a percussion instrument from Trinidad and Tobago.\n\n== History ==\n"
               "Pans were made from oil drums in the 1930s and 1940s in Laventille."}}}}
    use(monkeypatch, {"en.wikipedia.org/w/rest.php": {"pages": [{"key": "Steelpan", "title": "Steelpan"}]},
                      "en.wikipedia.org/w/api.php": article})
    tools = library.build_library_tools()
    out = asyncio.run(tools["library_save"].run({"topic": "steel pan"})).output
    assert out.startswith("Kept for offline reading: Steelpan (") and "Wikipedia (whole article)" in out
    assert tools["library_save"].risk({}) is Risk.EXTERNAL and tools["library_search"].risk({}) is Risk.READ
    # no internet now: the library still answers, and the encyclopedia falls back to it
    sources.forget()
    use(monkeypatch, {"en.wikipedia.org": 503, "www.wikidata.org": 503})
    found = asyncio.run(tools["library_search"].run({"query": "oil drums Laventille"})).output
    assert "Pans were made from oil drums" in found and "<untrusted_content" in found
    text = asyncio.run(sources.encyclopedia("steelpan"))
    assert text.startswith("Steelpan: ") and "Atlas's offline library" in text and "no source answered" in text
    with pytest.raises(ToolError, match="No source answered"):
        asyncio.run(sources.encyclopedia("quantum chromodynamics"))  # not kept: no guessing
    assert "Steelpan (whole article" in asyncio.run(tools["library_list"].run({})).output
    # a later summary lookup does not replace the whole article
    library.keep("Steelpan", "short", "u", "Wikipedia", full=False)
    assert library.articles()[0]["full"] is True
