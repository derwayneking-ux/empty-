"""Atlas's outside sources, each with backups.

For every kind of information Atlas fetches from outside, there is a short list of sources in order. When one does
not answer (down, blocked, changed, slow), the next one does, and the answer says which source it came from. A source
that just failed is rested for a few minutes, so the next request does not wait on it again.

Only sources the API survey (tests/api_survey.py) judged safe are here: HTTPS, no key or account, run by a government,
Wikimedia, a nonprofit or open-source project, or an established company with public terms, and nothing privacy-
sensitive sent beyond the question itself. Each lookup asks the user first (it reaches the internet).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from html import unescape
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx

from .tools import ToolError

UA = "Atlas/1.0 (personal assistant)"
REST_SECONDS = 300.0  # a source that failed is skipped for this long, unless every source has failed


class SourceError(Exception):
    pass


@dataclass
class Source:
    name: str
    fetch: Callable[..., Awaitable[Any]]  # (client, **query) -> result; raises SourceError, httpx errors or KeyError


_failed_at: dict[str, float] = {}


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers={"User-Agent": UA, "Accept": "*/*"})


FRESH_SECONDS = 600       # an answer is reused for 10 minutes (the same question, the same sources)
KEEP_SECONDS = 24 * 3600  # when no source answers, a copy up to a day old is used, and the answer says so
_answers: dict[tuple, tuple[float, Any, str]] = {}


def forget() -> None:
    """Forget saved answers and which sources failed (tests, and the "check again" of the live check)."""
    _answers.clear()
    _failed_at.clear()


def _saved_at(t: float) -> str:
    return time.strftime("%H:%M" if time.time() - t < 20 * 3600 else "%a %H:%M", time.localtime(t))


async def first_answer(sources: list[Source], client: httpx.AsyncClient | None = None, fresh_for: float = FRESH_SECONDS,
                       **query: Any) -> tuple[Any, str]:
    """The first good answer, and the name of the source that gave it. Sources that failed lately go last.

    The same question to the same sources within `fresh_for` seconds is answered from Atlas's copy, without going
    online; when every source fails, a copy up to a day old is used and the source's name says how old it is."""
    key = (tuple(x.name for x in sources), tuple(sorted((k, repr(v)) for k, v in query.items())))
    saved = _answers.get(key)
    if saved and time.time() - saved[0] < fresh_for:
        return saved[1], saved[2]
    now = time.time()
    order = sorted(sources, key=lambda s: now - _failed_at.get(s.name, 0) < REST_SECONDS)  # rested ones last
    problems = []
    own = client is None
    client = client or _client()
    try:
        for s in order:
            try:
                result = await s.fetch(client, **query)
            except (SourceError, httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
                _failed_at[s.name] = time.time()
                problems.append(f"{s.name}: {_why(exc)}")
                continue
            _failed_at.pop(s.name, None)
            _answers[key] = (time.time(), result, s.name)
            if len(_answers) > 300:  # the oldest go
                for k in sorted(_answers, key=lambda k: _answers[k][0])[:100]:
                    _answers.pop(k, None)
            return result, s.name
    finally:
        if own:
            await client.aclose()
    if saved and time.time() - saved[0] < KEEP_SECONDS:
        return saved[1], f"{saved[2]}, Atlas's copy from {_saved_at(saved[0])}: no source answered just now"
    raise ToolError("No source answered (" + "; ".join(problems) + ").")


def _why(exc: Exception) -> str:
    if isinstance(exc, SourceError):
        return str(exc)
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.HTTPError):
        return f"did not answer ({type(exc).__name__})"
    return "answered in a way Atlas could not read"


async def _json(client: httpx.AsyncClient, url: str, **params: Any) -> Any:
    r = await client.get(url, params=params or None)
    r.raise_for_status()
    return r.json()


# --------------------------------------------------------------------------- places


async def _geo_open_meteo(client, place: str) -> dict[str, Any]:
    r = (await _json(client, "https://geocoding-api.open-meteo.com/v1/search", name=place, count=1, language="en"))
    hit = (r.get("results") or [None])[0]
    if not hit:
        raise SourceError("no such place")
    where = ", ".join(x for x in (hit.get("name"), hit.get("admin1"), hit.get("country")) if x)
    return {"name": where, "lat": float(hit["latitude"]), "lon": float(hit["longitude"])}


async def _geo_nominatim(client, place: str) -> dict[str, Any]:
    r = await _json(client, "https://nominatim.openstreetmap.org/search", q=place, format="json", limit=1)
    if not r:
        raise SourceError("no such place")
    return {"name": r[0]["display_name"], "lat": float(r[0]["lat"]), "lon": float(r[0]["lon"])}


async def _geo_photon(client, place: str) -> dict[str, Any]:
    r = await _json(client, "https://photon.komoot.io/api/", q=place, limit=1)
    f = (r.get("features") or [None])[0]
    if not f:
        raise SourceError("no such place")
    p = f["properties"]
    lon, lat = f["geometry"]["coordinates"]
    return {"name": ", ".join(x for x in (p.get("name"), p.get("state"), p.get("country")) if x), "lat": lat, "lon": lon}


PLACES = [Source("Open-Meteo geocoding", _geo_open_meteo), Source("OpenStreetMap Nominatim", _geo_nominatim),
          Source("Photon (OpenStreetMap)", _geo_photon)]


# --------------------------------------------------------------------------- weather

WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow",
       73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers", 82: "violent showers",
       85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm", 96: "thunderstorm with hail",
       99: "thunderstorm with heavy hail"}


async def _wx_open_meteo(client, lat: float, lon: float) -> dict[str, Any]:
    r = await _json(client, "https://api.open-meteo.com/v1/forecast", latitude=lat, longitude=lon, timezone="auto",
                    forecast_days=3, current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                    daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max")
    c, d = r["current"], r["daily"]
    days = [{"date": d["time"][i], "sky": WMO.get(int(d["weather_code"][i]), "mixed"),
             "high": d["temperature_2m_max"][i], "low": d["temperature_2m_min"][i],
             "rain_chance": d["precipitation_probability_max"][i]} for i in range(len(d["time"]))]
    return {"now": {"temp": c["temperature_2m"], "feels": c["apparent_temperature"],
                    "sky": WMO.get(int(c["weather_code"]), "mixed"), "wind_kmh": c["wind_speed_10m"]}, "days": days}


async def _wx_met_norway(client, lat: float, lon: float) -> dict[str, Any]:
    r = await _json(client, "https://api.met.no/weatherapi/locationforecast/2.0/compact", lat=round(lat, 4), lon=round(lon, 4))
    series = r["properties"]["timeseries"]
    first = series[0]["data"]
    sky = (first.get("next_1_hours") or first.get("next_6_hours") or {}).get("summary", {}).get("symbol_code", "")
    by_day: dict[str, list[float]] = {}
    for t in series:
        by_day.setdefault(t["time"][:10], []).append(t["data"]["instant"]["details"]["air_temperature"])
    days = [{"date": k, "sky": "", "high": max(v), "low": min(v), "rain_chance": None} for k, v in list(by_day.items())[:3]]
    det = first["instant"]["details"]
    return {"now": {"temp": det["air_temperature"], "feels": None, "sky": sky.split("_")[0].replace("partlycloudy",
            "partly cloudy").replace("lightrain", "light rain").replace("heavyrain", "heavy rain"),
            "wind_kmh": round(det.get("wind_speed", 0) * 3.6, 1)}, "days": days}


WEATHER = [Source("Open-Meteo", _wx_open_meteo), Source("MET Norway (yr.no)", _wx_met_norway)]


async def weather(place: str) -> str:
    place = " ".join(str(place).split())[:120]
    if not place:
        raise ToolError("Which place?")
    async with _client() as c:
        where, geo_by = await first_answer(PLACES, c, place=place)
        w, wx_by = await first_answer(WEATHER, c, lat=where["lat"], lon=where["lon"])
    n = w["now"]
    lines = [f"Weather in {where['name']}: {n['temp']:g}°C"
             + (f" (feels like {n['feels']:g}°C)" if n.get("feels") is not None else "")
             + (f", {n['sky']}" if n.get("sky") else "") + f", wind {n['wind_kmh']:g} km/h."]
    for d in w["days"]:
        day = datetime.fromisoformat(d["date"]).strftime("%a %d %b")
        lines.append(f"- {day}: {d['low']:g} to {d['high']:g}°C" + (f", {d['sky']}" if d["sky"] else "")
                     + (f", {d['rain_chance']:g}% chance of rain" if d.get("rain_chance") is not None else ""))
    lines.append(f"(Weather from {wx_by}; place found by {geo_by}.)")
    return "\n".join(lines)


# --------------------------------------------------------------------------- money


async def _fx_frankfurter(client, amount: float, frm: str, to: str, host: str = "api.frankfurter.dev/v1") -> dict[str, Any]:
    r = await _json(client, f"https://{host}/latest", base=frm, symbols=to)
    return {"rate": float(r["rates"][to]), "date": r.get("date", "")}


async def _fx_frankfurter_app(client, amount: float, frm: str, to: str) -> dict[str, Any]:
    r = await _json(client, "https://api.frankfurter.app/latest", **{"from": frm, "to": to})
    return {"rate": float(r["rates"][to]), "date": r.get("date", "")}


async def _fx_er_api(client, amount: float, frm: str, to: str) -> dict[str, Any]:
    r = await _json(client, f"https://open.er-api.com/v6/latest/{frm}")
    if r.get("result") != "success":
        raise SourceError(str(r.get("error-type", "an error")))
    return {"rate": float(r["rates"][to]), "date": str(r.get("time_last_update_utc", ""))[:16]}


CURRENCY = [Source("Frankfurter (European Central Bank rates)", _fx_frankfurter),
            Source("Frankfurter (second address)", _fx_frankfurter_app),
            Source("ExchangeRate-API", _fx_er_api)]
_CODES = {"dollar": "USD", "dollars": "USD", "usd": "USD", "$": "USD", "euro": "EUR", "euros": "EUR", "€": "EUR",
          "pound": "GBP", "pounds": "GBP", "sterling": "GBP", "£": "GBP", "yen": "JPY", "¥": "JPY", "rupee": "INR",
          "rupees": "INR", "yuan": "CNY", "renminbi": "CNY", "franc": "CHF", "francs": "CHF", "won": "KRW",
          "peso": "MXN", "pesos": "MXN", "real": "BRL", "reais": "BRL", "rand": "ZAR", "krona": "SEK", "krone": "NOK",
          # the Caribbean
          "tt dollars": "TTD", "tt dollar": "TTD", "tt$": "TTD", "trini dollars": "TTD", "trinidad dollars": "TTD",
          "jamaican dollars": "JMD", "jamaican dollar": "JMD", "j$": "JMD", "barbados dollars": "BBD",
          "bajan dollars": "BBD", "bds$": "BBD", "ec dollars": "XCD", "eastern caribbean dollars": "XCD", "ec$": "XCD",
          "guyana dollars": "GYD", "guyanese dollars": "GYD", "bahamian dollars": "BSD", "belize dollars": "BZD",
          "cayman dollars": "KYD", "us dollars": "USD", "us$": "USD", "euros": "EUR"}


def currency_code(text: str) -> str:
    t = str(text).strip().lower()
    code = _CODES.get(t, t.upper())
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise ToolError(f"'{text}' is not a currency Atlas knows; use a code like USD, EUR or GBP.")
    return code


async def convert(amount: float, frm: str, to: str) -> str:
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        m = re.search(r"\d[\d,]*(?:\.\d+)?", str(amount))  # "100 US dollars", "$1,250.50"
        if not m:
            raise ToolError("How much? Give a number.")
        amount = float(m.group(0).replace(",", ""))
    frm, to = currency_code(frm), currency_code(to)
    if frm == to:
        return f"{amount:,.2f} {frm} is {amount:,.2f} {to}."
    r, by = await first_answer(CURRENCY, amount=amount, frm=frm, to=to)
    return (f"{amount:,.2f} {frm} is {amount * r['rate']:,.2f} {to} (1 {frm} = {r['rate']:.4f} {to}, rate of "
            f"{r['date'] or 'today'}, from {by}). Rates are for information; banks and card providers add their own margin.")


# --------------------------------------------------------------------------- words


def _plain(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", "", html)).split())


async def _def_wiktionary(client, word: str) -> list[tuple[str, str]]:
    r = await _json(client, f"https://en.wiktionary.org/api/rest_v1/page/definition/{quote(word)}")
    out = [(e.get("partOfSpeech", ""), _plain(d["definition"])) for e in r.get("en", []) for d in e.get("definitions", [])
           if _plain(d.get("definition", ""))]
    if not out:
        raise SourceError("no English definition")
    return out


async def _def_free_dictionary(client, word: str) -> list[tuple[str, str]]:
    r = await _json(client, f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(word)}")
    return [(m.get("partOfSpeech", ""), d["definition"]) for e in r for m in e.get("meanings", [])
            for d in m.get("definitions", [])]


DICTIONARY = [Source("Wiktionary", _def_wiktionary), Source("Free Dictionary API", _def_free_dictionary)]


async def define(word: str) -> str:
    word = str(word).strip().lower()[:60]
    if not re.fullmatch(r"[a-z][a-z' -]*", word):
        raise ToolError("Which word?")
    senses, by = await first_answer(DICTIONARY, word=word)
    lines = [f"{word}:"] + [f"- ({pos.lower()}) {text}" if pos else f"- {text}" for pos, text in senses[:6]]
    return "\n".join(lines) + f"\n(From {by}.)"


# --------------------------------------------------------------------------- encyclopedia


async def _wikipedia(client, topic: str, lang: str = "en") -> dict[str, str]:
    s = await _json(client, f"https://{lang}.wikipedia.org/w/rest.php/v1/search/page", q=topic, limit=1)
    key = (s.get("pages") or [{}])[0].get("key")
    if not key:
        raise SourceError("no article")
    r = await _json(client, f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(key)}")
    if not r.get("extract"):
        raise SourceError("an empty article")
    return {"title": r["title"], "text": r["extract"], "url": r["content_urls"]["desktop"]["page"]}


async def _wikidata(client, topic: str, lang: str = "en") -> dict[str, str]:
    r = await _json(client, "https://www.wikidata.org/w/api.php", action="wbsearchentities", search=topic,
                    language=lang, format="json", limit=1)
    hit = (r.get("search") or [None])[0]
    if not hit or not hit.get("description"):
        raise SourceError("nothing found")
    return {"title": hit.get("label", topic), "text": hit["description"], "url": hit.get("concepturi", "")}


ENCYCLOPEDIA = [Source("Wikipedia", _wikipedia), Source("Wikidata", _wikidata)]


async def encyclopedia(topic: str, lang: str = "en") -> str:
    topic = " ".join(str(topic).split())[:200]
    lang = lang if re.fullmatch(r"[a-z]{2,3}", str(lang or "")) else "en"
    if not topic:
        raise ToolError("About what?")
    from . import library

    try:
        r, by = await first_answer(ENCYCLOPEDIA, topic=topic, lang=lang)
    except ToolError:
        hits = library.search(topic, 1)  # no internet: the offline library, if it has the topic
        if hits and any(w in hits[0]["title"].lower() for w in topic.lower().split() if len(w) > 2):
            h = hits[0]
            return (f"{h['title']}: {h['passage']}\nSource: Atlas's offline library ({h['url']}); no source answered "
                    "just now.")
        raise
    try:
        library.keep(r["title"], r["text"], r["url"], by, full=False)  # every lookup also goes in the library
    except OSError:
        pass
    return f"{r['title']}: {r['text']}\nSource: {by}, {r['url']}"


# --------------------------------------------------------------------------- public holidays

COUNTRIES = {"uk": "GB", "united kingdom": "GB", "britain": "GB", "great britain": "GB", "england": "GB",
             "scotland": "GB", "wales": "GB", "us": "US", "usa": "US", "united states": "US", "america": "US",
             "canada": "CA", "australia": "AU", "new zealand": "NZ", "ireland": "IE", "germany": "DE", "france": "FR",
             "spain": "ES", "italy": "IT", "netherlands": "NL", "belgium": "BE", "portugal": "PT", "austria": "AT",
             "switzerland": "CH", "sweden": "SE", "norway": "NO", "denmark": "DK", "finland": "FI", "poland": "PL",
             "czechia": "CZ", "czech republic": "CZ", "hungary": "HU", "greece": "GR", "romania": "RO",
             "japan": "JP", "south korea": "KR", "korea": "KR", "china": "CN", "india": "IN", "brazil": "BR",
             "mexico": "MX", "argentina": "AR", "south africa": "ZA", "nigeria": "NG", "kenya": "KE", "egypt": "EG",
             "jamaica": "JM", "philippines": "PH", "singapore": "SG", "indonesia": "ID", "turkey": "TR",
             "ukraine": "UA", "russia": "RU",
             # the Caribbean
             "trinidad": "TT", "tobago": "TT", "trinidad and tobago": "TT", "t&t": "TT", "tt": "TT",
             "barbados": "BB", "bahamas": "BS", "the bahamas": "BS", "guyana": "GY", "belize": "BZ", "grenada": "GD",
             "st lucia": "LC", "saint lucia": "LC", "st vincent": "VC", "saint vincent": "VC", "dominica": "DM",
             "antigua": "AG", "antigua and barbuda": "AG", "st kitts": "KN", "saint kitts": "KN", "suriname": "SR",
             "haiti": "HT", "dominican republic": "DO", "cuba": "CU", "puerto rico": "PR", "aruba": "AW",
             "curacao": "CW", "curaçao": "CW", "cayman islands": "KY", "bermuda": "BM"}


def country_code(text: str) -> str:
    t = " ".join(str(text).lower().split())
    code = COUNTRIES.get(t, t.upper())
    if not re.fullmatch(r"[A-Z]{2}", code):
        raise ToolError(f"Which country? '{text}' is not one Atlas knows; a two-letter code such as GB or US works.")
    return code


async def _hol_nager(client, code: str, year: int) -> list[tuple[str, str]]:
    r = await _json(client, f"https://date.nager.at/api/v3/PublicHolidays/{year}/{code}")
    if not r:
        raise SourceError("no holidays listed")
    return [(h["date"], h["name"] + (f" ({h['localName']})" if h.get("localName") and h["localName"] != h["name"] else ""))
            for h in r]


async def _hol_openholidays(client, code: str, year: int) -> list[tuple[str, str]]:
    r = await _json(client, "https://openholidaysapi.org/PublicHolidays", countryIsoCode=code, languageIsoCode="EN",
                    validFrom=f"{year}-01-01", validTo=f"{year}-12-31")
    if not r:
        raise SourceError("no holidays listed")
    return [(h["startDate"], next((n["text"] for n in h.get("name", []) if n.get("language") == "EN"),
                                  (h.get("name") or [{}])[0].get("text", "?"))) for h in r]


async def _hol_gov_uk(client, code: str, year: int) -> list[tuple[str, str]]:
    if code != "GB":
        raise SourceError("only for the UK")
    r = await _json(client, "https://www.gov.uk/bank-holidays.json")
    return [(e["date"], e["title"]) for e in r["england-and-wales"]["events"] if e["date"].startswith(str(year))]


HOLIDAYS = [Source("Nager.Date", _hol_nager), Source("OpenHolidays", _hol_openholidays), Source("GOV.UK", _hol_gov_uk)]


async def holidays(country: str, year: int | None = None) -> str:
    code = country_code(country)
    year = int(year or date.today().year)
    if not 1900 <= year <= 2100:
        raise ToolError("Which year?")
    days, by = await first_answer(HOLIDAYS, code=code, year=year)
    today = date.today().isoformat()
    lines = [f"Public holidays in {code}, {year}:"] + [
        f"- {datetime.fromisoformat(d).strftime('%a %d %b')}: {name}" + (" (next)" if d >= today and not any(
            d2 >= today for d2, _ in days[:i]) else "") for i, (d, name) in enumerate(sorted(days))]
    return "\n".join(lines) + f"\n(From {by}.)"


# --------------------------------------------------------------------------- news

FEEDS = {
    "top": [("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"), ("NPR", "https://feeds.npr.org/1001/rss.xml"),
            ("The Guardian", "https://www.theguardian.com/international/rss"), ("DW", "https://rss.dw.com/rdf/rss-en-all")],
    "world": [("BBC News", "https://feeds.bbci.co.uk/news/world/rss.xml"), ("NPR", "https://feeds.npr.org/1004/rss.xml"),
              ("The Guardian", "https://www.theguardian.com/world/rss"),
              ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"), ("DW", "https://rss.dw.com/rdf/rss-en-all")],
    "technology": [("BBC News", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
                   ("NPR", "https://feeds.npr.org/1019/rss.xml"),
                   ("The Guardian", "https://www.theguardian.com/uk/technology/rss")],
    "science": [("BBC News", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
                ("NPR", "https://feeds.npr.org/1007/rss.xml"), ("The Guardian", "https://www.theguardian.com/science/rss")],
    "business": [("BBC News", "https://feeds.bbci.co.uk/news/business/rss.xml"),
                 ("NPR", "https://feeds.npr.org/1006/rss.xml"), ("The Guardian", "https://www.theguardian.com/business/rss")],
    "health": [("BBC News", "https://feeds.bbci.co.uk/news/health/rss.xml"), ("NPR", "https://feeds.npr.org/1128/rss.xml"),
               ("The Guardian", "https://www.theguardian.com/society/health/rss")],
}
_TOPIC = {"tech": "technology", "technology": "technology", "science": "science", "environment": "science",
          "business": "business", "money": "business", "economy": "business", "health": "health", "world": "world",
          "international": "world", "top": "top", "": "top", "latest": "top", "general": "top"}


def parse_feed(xml: str, limit: int = 8) -> list[dict[str, str]]:
    """Items from RSS or RDF, read with plain patterns (no XML entity expansion from outside text)."""
    out = []
    for item in re.findall(r"<item\b[^>]*>(.*?)</item>", xml, re.S | re.I)[: limit * 2]:
        def field(tag: str) -> str:
            m = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", item, re.S | re.I)
            raw = m.group(1) if m else ""
            raw = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", raw, flags=re.S)
            return _plain(raw)
        title, link = field("title"), field("link")
        if title and link.startswith("https://"):
            out.append({"title": title, "link": link, "date": field("pubDate") or field("dc:date")})
        if len(out) >= limit:
            break
    return out


def _feed_source(name: str, url: str) -> Source:
    async def fetch(client, **_: Any) -> list[dict[str, str]]:
        r = await client.get(url)
        r.raise_for_status()
        items = parse_feed(r.text)
        if not items:
            raise SourceError("no stories")
        return items
    return Source(name, fetch)


async def news(topic: str = "") -> str:
    key = _TOPIC.get(str(topic).strip().lower(), None)
    if key is None:
        raise ToolError("Which kind of news: top, world, technology, science, business or health?")
    items, by = await first_answer([_feed_source(n, u) for n, u in FEEDS[key]])
    return "\n".join([f"Headlines ({key}), from {by}:"] + [f"- {i['title']} ({i['link']})" for i in items])


# --------------------------------------------------------------------------- is it down?

STATUS_PAGES = {"claude": ("Anthropic (Claude)", "https://status.anthropic.com"), "anthropic": ("Anthropic (Claude)", "https://status.anthropic.com"),
                "openai": ("OpenAI", "https://status.openai.com"), "chatgpt": ("OpenAI", "https://status.openai.com"),
                "groq": ("Groq", "https://groqstatus.com"), "openrouter": ("OpenRouter", "https://status.openrouter.ai"),
                "github": ("GitHub", "https://www.githubstatus.com"), "cloudflare": ("Cloudflare", "https://www.cloudflarestatus.com"),
                "discord": ("Discord", "https://discordstatus.com"), "dropbox": ("Dropbox", "https://status.dropbox.com"),
                "zoom": ("Zoom", "https://status.zoom.us")}


async def service_status(service: str) -> str:
    key = re.sub(r"[^a-z]", "", str(service).lower())
    if key not in STATUS_PAGES:
        raise ToolError("Atlas can check: " + ", ".join(sorted({v[0] for v in STATUS_PAGES.values()})) + ".")
    name, base = STATUS_PAGES[key]

    async def page(client, **_: Any) -> dict[str, str]:
        r = await _json(client, f"{base}/api/v2/status.json")
        return {"indicator": r["status"]["indicator"], "description": r["status"]["description"]}

    s, _ = await first_answer([Source(f"{name} status page", page)], fresh_for=60)
    calm = s["indicator"] == "none"
    return (f"{name}: {s['description']}." + ("" if calm else f" (Their status page reports a {s['indicator']} problem.)")
            + f"\n(From {base}, the company's own status page.)")


# --------------------------------------------------------------------------- the tools


def build_source_tools() -> dict[str, Any]:
    from .security import Risk
    from .tools import Tool, ToolResult, _obj

    s = {"type": "string"}

    def tool(name: str, description: str, props: dict[str, Any], required: list[str],
             run: Callable[[dict[str, Any]], Awaitable[str]]) -> Tool:
        async def go(a: dict[str, Any]) -> ToolResult:
            return ToolResult(True, await run(a))
        return Tool(name, description + " Looks it up on the internet, so the user approves it.", _obj(props, required),
                    lambda a: Risk.EXTERNAL, go)

    return {
        "weather": tool("weather", "Current weather and the next days' forecast for a place (Open-Meteo, MET Norway "
                        "as backup).", {"place": s}, ["place"], lambda a: weather(a.get("place", ""))),
        "currency_convert": tool("currency_convert", "Convert money between currencies at today's rate (European "
                                 "Central Bank rates, with backups).", {"amount": {"type": "number"}, "from": s, "to": s},
                                 ["amount", "from", "to"],
                                 lambda a: convert(a.get("amount", 1), a.get("from", ""), a.get("to", ""))),
        "word_define": tool("word_define", "What an English word means (Wiktionary, Free Dictionary as backup).",
                            {"word": s}, ["word"], lambda a: define(a.get("word", ""))),
        "encyclopedia": tool("encyclopedia", "A short, sourced summary of a person, place, thing or idea (Wikipedia, "
                             "Wikidata as backup). lang: a Wikipedia language code such as en, de, fr, es, ja.",
                             {"topic": s, "lang": s}, ["topic"],
                             lambda a: encyclopedia(a.get("topic", ""), a.get("lang") or "en")),
        "public_holidays": tool("public_holidays", "Public holidays of a country in a year (Nager.Date, OpenHolidays, "
                                "GOV.UK).", {"country": s, "year": {"type": "integer"}}, ["country"],
                                lambda a: holidays(a.get("country", ""), a.get("year"))),
        "news_headlines": tool("news_headlines", "Today's headlines with links: top, world, technology, science, "
                               "business or health (BBC, NPR, The Guardian, Al Jazeera, DW).", {"topic": s}, [],
                               lambda a: news(a.get("topic", ""))),
        "service_status": tool("service_status", "Whether an online service is down, from its own status page: "
                               "Claude (Anthropic), OpenAI, Groq, OpenRouter, GitHub, Cloudflare, Discord, Dropbox, Zoom.",
                               {"service": s}, ["service"], lambda a: service_status(a.get("service", ""))),
    }
