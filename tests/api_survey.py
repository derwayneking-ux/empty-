"""A live survey of free public APIs that Atlas could use as sources and backups, judged for safety, then probed.

Each candidate has who runs it (trust), what it would send that matters for privacy, a real request, and a check that
the answer is what it should be. The probe runs from the build machine (GitHub Actions) with a plain user agent and
no personal data: only harmless sample queries. Safe = HTTPS, no key or account, a trusted operator (government,
Wikimedia, a nonprofit or open-source project, or an established company with public terms), nothing privacy-
sensitive sent, and the live probe passed. Atlas only uses sources that are safe by this survey.

    python tests/api_survey.py [report.json]
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from typing import Any, Callable

import httpx

GOV, WIKI, OPEN, CO, HOBBY = "government", "Wikimedia", "nonprofit or open source", "established company", "hobby"
TRUSTED = {GOV, WIKI, OPEN, CO}
UA = "Atlas-API-survey/1.0 (a personal assistant checking which public sources answer)"


def has(*keys: str) -> Callable[[Any], bool]:
    def check(body: Any) -> bool:
        if isinstance(body, str):
            return all(k in body for k in keys)
        if isinstance(body, list):
            return bool(body) and (not keys or (isinstance(body[0], dict) and all(k in body[0] for k in keys)))
        return isinstance(body, dict) and all(k in body for k in keys)
    return check


def nonempty_list(body: Any) -> bool:
    return isinstance(body, list) and len(body) > 0


RSS = has("<rss")
ATOM = has("<feed")

# (category, name, operator, trust, url, check, privacy flags, what Atlas would use it for)
CANDIDATES: list[tuple[str, str, str, str, str, Callable[[Any], bool], str, str]] = [
    # ---- weather and the earth
    ("weather", "Open-Meteo forecast", "Open-Meteo (open source)", OPEN,
     "https://api.open-meteo.com/v1/forecast?latitude=51.5&longitude=-0.12&current=temperature_2m,weather_code", has("current"), "", "weather"),
    ("weather", "MET Norway locationforecast", "Norwegian Meteorological Institute", GOV,
     "https://api.met.no/weatherapi/locationforecast/2.0/compact?lat=51.5&lon=-0.12", has("properties"), "", "weather backup"),
    ("weather", "US National Weather Service", "NOAA (US government)", GOV,
     "https://api.weather.gov/points/38.8894,-77.0352", has("properties"), "", "US weather"),
    ("weather", "Bright Sky (DWD data)", "Bright Sky (open source)", OPEN,
     "https://api.brightsky.dev/current_weather?lat=52.52&lon=13.4", has("weather"), "", "German weather"),
    ("weather", "wttr.in", "Igor Chubin (personal project)", HOBBY, "https://wttr.in/London?format=j1", has("current_condition"), "", ""),
    ("weather", "7Timer!", "7Timer (personal project)", HOBBY,
     "https://www.7timer.info/bin/api.pl?lon=-0.12&lat=51.5&product=civil&output=json", has("dataseries"), "", ""),
    ("weather", "Open-Meteo air quality", "Open-Meteo (open source)", OPEN,
     "https://air-quality-api.open-meteo.com/v1/air-quality?latitude=51.5&longitude=-0.12&current=pm10,pm2_5", has("current"), "", "air quality"),
    ("weather", "Open-Meteo elevation", "Open-Meteo (open source)", OPEN,
     "https://api.open-meteo.com/v1/elevation?latitude=52.52&longitude=13.41", has("elevation"), "", ""),
    ("weather", "Open-Meteo flood", "Open-Meteo (open source)", OPEN,
     "https://flood-api.open-meteo.com/v1/flood?latitude=59.9&longitude=10.75&daily=river_discharge", has("daily"), "", ""),
    ("weather", "Sunrise-Sunset.org", "Sunrise-Sunset.org", HOBBY, "https://api.sunrise-sunset.org/json?lat=51.5&lng=-0.12", has("results"), "", ""),
    ("earth", "USGS earthquakes (week)", "US Geological Survey", GOV,
     "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/significant_week.geojson", has("features"), "", "earthquakes"),
    ("earth", "NASA EONET natural events", "NASA", GOV, "https://eonet.gsfc.nasa.gov/api/v3/events?limit=1", has("events"), "", ""),
    ("earth", "UK carbon intensity", "National Grid ESO", GOV, "https://api.carbonintensity.org.uk/intensity", has("data"), "", ""),
    ("earth", "Global warming data", "global-warming.org (personal project)", HOBBY,
     "https://global-warming.org/api/temperature-api", has("result"), "", ""),
    # ---- places
    ("places", "Open-Meteo geocoding", "Open-Meteo (open source)", OPEN,
     "https://geocoding-api.open-meteo.com/v1/search?name=London&count=1", has("results"), "", "place names to coordinates"),
    ("places", "Nominatim (OpenStreetMap)", "OpenStreetMap Foundation", OPEN,
     "https://nominatim.openstreetmap.org/search?q=London&format=json&limit=1", nonempty_list, "", "place names backup"),
    ("places", "Photon (OpenStreetMap)", "komoot (open source)", CO, "https://photon.komoot.io/api/?q=London&limit=1", has("features"), "", "place names backup"),
    ("places", "Zippopotam.us", "Zippopotam.us", HOBBY, "https://api.zippopotam.us/us/90210", has("places"), "", ""),
    ("places", "Postcodes.io (UK)", "Ideal Postcodes (open source)", CO, "https://api.postcodes.io/postcodes/SW1A1AA", has("result"), "", "UK postcodes"),
    ("places", "REST Countries", "REST Countries (open source)", OPEN, "https://restcountries.com/v3.1/name/france", nonempty_list, "", "country facts"),
    ("places", "CountriesNow", "CountriesNow (personal project)", HOBBY, "https://countriesnow.space/api/v0.1/countries/capital", has("data"), "", ""),
    ("places", "OSRM demo routing", "Project OSRM (demo server)", OPEN,
     "https://router.project-osrm.org/route/v1/driving/13.388860,52.517037;13.397634,52.529407?overview=false", has("routes"),
     "demo server: not for regular use", ""),
    ("places", "TfL line status", "Transport for London", GOV, "https://api.tfl.gov.uk/Line/Mode/tube/Status", nonempty_list, "", "London transport"),
    ("places", "OpenSky flights", "OpenSky Network (nonprofit)", OPEN,
     "https://opensky-network.org/api/states/all?lamin=45.8&lomin=5.9&lamax=47.8&lomax=10.5", has("states"), "", ""),
    ("places", "Where the ISS at", "wheretheiss.at", HOBBY, "https://api.wheretheiss.at/v1/satellites/25544", has("latitude"), "", ""),
    ("places", "Open Notify ISS (HTTPS)", "Open Notify (personal project)", HOBBY, "https://api.open-notify.org/iss-now.json",
     has("iss_position"), "HTTP only", ""),
    ("places", "ipapi.co (where am I)", "ipapi.co", CO, "https://ipapi.co/json/", has("city"), "reveals your location from your IP", ""),
    ("places", "ipinfo.io", "ipinfo.io", CO, "https://ipinfo.io/json", has("ip"), "reveals your location from your IP", ""),
    ("places", "ipify", "ipify", CO, "https://api.ipify.org?format=json", has("ip"), "reveals your IP", ""),
    # ---- money
    ("money", "Frankfurter (ECB rates)", "Frankfurter (open source)", OPEN,
     "https://api.frankfurter.dev/v1/latest?base=EUR&symbols=USD", has("rates"), "", "currency"),
    ("money", "Frankfurter (old address)", "Frankfurter (open source)", OPEN,
     "https://api.frankfurter.app/latest?from=EUR&to=USD", has("rates"), "", "currency backup"),
    ("money", "ECB data portal", "European Central Bank", GOV,
     "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?lastNObservations=1&format=jsondata", has("dataSets"), "", ""),
    ("money", "ExchangeRate-API open", "ExchangeRate-API", CO, "https://open.er-api.com/v6/latest/USD", has("rates"), "", "currency backup"),
    ("money", "fawazahmed0 currency-api", "fawazahmed0 (open source, personal)", HOBBY,
     "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/eur.json", has("eur"), "", ""),
    ("money", "CoinGecko ping", "CoinGecko", CO, "https://api.coingecko.com/api/v3/ping", has("gecko_says"), "", ""),
    ("money", "Kraken ticker", "Kraken", CO, "https://api.kraken.com/0/public/Ticker?pair=XBTUSD", has("result"), "", ""),
    ("money", "Coinbase spot price", "Coinbase", CO, "https://api.coinbase.com/v2/prices/BTC-USD/spot", has("data"), "", ""),
    ("money", "CoinCap", "CoinCap", CO, "https://api.coincap.io/v2/assets/bitcoin", has("data"), "", ""),
    # ---- words and language
    ("words", "Wiktionary definitions", "Wikimedia Foundation", WIKI,
     "https://en.wiktionary.org/api/rest_v1/page/definition/serendipity", has("en"), "", "definitions"),
    ("words", "Free Dictionary API", "dictionaryapi.dev (open source)", OPEN,
     "https://api.dictionaryapi.dev/api/v2/entries/en/serendipity", nonempty_list, "", "definitions backup"),
    ("words", "Datamuse", "Datamuse", CO, "https://api.datamuse.com/words?ml=happy&max=3", nonempty_list, "", "synonyms"),
    ("words", "MyMemory translation", "Translated srl", CO, "https://api.mymemory.translated.net/get?q=hello&langpair=en|fr",
     has("responseData"), "sends your text to a translation company", ""),
    ("words", "Lingva (public instance)", "Lingva (open source, volunteer server)", HOBBY,
     "https://lingva.ml/api/v1/en/fr/hello", has("translation"), "sends your text to a volunteer server", ""),
    ("words", "LibreTranslate (public)", "LibreTranslate", OPEN, "https://libretranslate.com/languages", nonempty_list, "", ""),
    ("words", "PoetryDB", "PoetryDB (personal project)", HOBBY, "https://poetrydb.org/title/Ozymandias", nonempty_list, "", ""),
    # ---- knowledge
    ("knowledge", "Wikipedia page summary", "Wikimedia Foundation", WIKI,
     "https://en.wikipedia.org/api/rest_v1/page/summary/Boiling_point", has("extract"), "", "encyclopedia"),
    ("knowledge", "Wikipedia search", "Wikimedia Foundation", WIKI,
     "https://en.wikipedia.org/w/rest.php/v1/search/page?q=boiling%20point&limit=1", has("pages"), "", "web search backup"),
    ("knowledge", "Wikidata search", "Wikimedia Foundation", WIKI,
     "https://www.wikidata.org/w/api.php?action=wbsearchentities&search=Paris&language=en&format=json", has("search"), "", "encyclopedia backup"),
    ("knowledge", "Wikipedia on this day", "Wikimedia Foundation", WIKI,
     "https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/events/12/06", has("events"), "", "on this day"),
    ("knowledge", "Wikimedia Commons search", "Wikimedia Foundation", WIKI,
     "https://commons.wikimedia.org/w/api.php?action=query&list=search&srsearch=cat&srnamespace=6&format=json&srlimit=1",
     has("query"), "", ""),
    ("knowledge", "DBpedia lookup", "DBpedia Association", OPEN,
     "https://lookup.dbpedia.org/api/search?query=Berlin&format=json&maxResults=1", has("docs"), "", ""),
    ("knowledge", "Open Library search", "Internet Archive", OPEN, "https://openlibrary.org/search.json?q=dune&limit=1", has("docs"), "", "books"),
    ("knowledge", "Gutendex (Project Gutenberg)", "Gutendex (open source)", OPEN, "https://gutendex.com/books/?search=dickens", has("results"), "", ""),
    ("knowledge", "Google Books", "Google", CO, "https://www.googleapis.com/books/v1/volumes?q=dune&maxResults=1", has("items"), "", ""),
    ("knowledge", "Crossref", "Crossref (nonprofit)", OPEN, "https://api.crossref.org/works?query=climate&rows=1", has("message"), "", "papers"),
    ("knowledge", "arXiv", "Cornell University", OPEN, "https://export.arxiv.org/api/query?search_query=all:electron&max_results=1",
     has("<entry>"), "", "papers"),
    ("knowledge", "PubMed search", "US National Library of Medicine", GOV,
     "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term=aspirin&retmode=json&retmax=1",
     has("esearchresult"), "", "medical papers"),
    ("knowledge", "OpenAlex", "OurResearch (nonprofit)", OPEN, "https://api.openalex.org/works?search=climate&per-page=1", has("results"), "", "papers"),
    ("knowledge", "Semantic Scholar", "Allen Institute for AI", OPEN,
     "https://api.semanticscholar.org/graph/v1/paper/search?query=transformer&limit=1", has("data"), "", ""),
    ("knowledge", "NASA picture of the day", "NASA", GOV, "https://api.nasa.gov/planetary/apod?api_key=DEMO_KEY", has("title"),
     "shared demo key, low limits", ""),
    ("knowledge", "Library of Congress", "US Library of Congress", GOV, "https://www.loc.gov/search/?q=lincoln&fo=json&c=1", has("results"), "", ""),
    ("knowledge", "The Met collection", "The Metropolitan Museum of Art", OPEN,
     "https://collectionapi.metmuseum.org/public/collection/v1/search?q=sunflowers", has("objectIDs"), "", ""),
    ("knowledge", "Art Institute of Chicago", "Art Institute of Chicago", OPEN,
     "https://api.artic.edu/api/v1/artworks/search?q=cats&limit=1", has("data"), "", ""),
    ("knowledge", "Open Trivia DB", "Pixeltail Games", CO, "https://opentdb.com/api.php?amount=1", has("results"), "", ""),
    ("knowledge", "DuckDuckGo instant answers", "DuckDuckGo", CO, "https://api.duckduckgo.com/?q=python&format=json&no_html=1",
     has("Heading"), "", ""),
    # ---- dates and holidays
    ("dates", "Nager.Date holidays", "Nager.Date (open source)", OPEN, "https://date.nager.at/api/v3/PublicHolidays/2026/GB",
     nonempty_list, "", "public holidays"),
    ("dates", "OpenHolidays API", "OpenHolidays (nonprofit)", OPEN,
     "https://openholidaysapi.org/PublicHolidays?countryIsoCode=DE&languageIsoCode=EN&validFrom=2026-01-01&validTo=2026-12-31",
     nonempty_list, "", "public holidays backup"),
    ("dates", "UK bank holidays", "UK Government (GOV.UK)", GOV, "https://www.gov.uk/bank-holidays.json", has("england-and-wales"), "", "UK holidays"),
    ("dates", "WorldTimeAPI", "WorldTimeAPI (personal project)", HOBBY, "https://worldtimeapi.org/api/timezone/Europe/London", has("datetime"), "", ""),
    ("dates", "TimeAPI.io", "TimeAPI.io", CO, "https://timeapi.io/api/Time/current/zone?timeZone=Europe/London", has("dateTime"), "", ""),
    # ---- news
    ("news", "BBC News", "BBC", CO, "https://feeds.bbci.co.uk/news/rss.xml", RSS, "", "news"),
    ("news", "NPR News", "NPR", OPEN, "https://feeds.npr.org/1001/rss.xml", RSS, "", "news backup"),
    ("news", "The Guardian (world)", "Guardian News & Media", CO, "https://www.theguardian.com/world/rss", RSS, "", "news backup"),
    ("news", "Al Jazeera", "Al Jazeera", CO, "https://www.aljazeera.com/xml/rss/all.xml", RSS, "", "news backup"),
    ("news", "DW", "Deutsche Welle (public broadcaster)", GOV, "https://rss.dw.com/rdf/rss-en-all", has("<rdf:RDF"), "", "news backup"),
    ("news", "UN News", "United Nations", GOV, "https://news.un.org/feed/subscribe/en/news/all/rss.xml", RSS, "", "news backup"),
    ("news", "France 24", "France Médias Monde (public)", GOV, "https://www.france24.com/en/rss", RSS, "", ""),
    ("news", "Sky News (world)", "Sky", CO, "https://feeds.skynews.com/feeds/rss/world.xml", RSS, "", ""),
    ("news", "CBC top stories", "CBC/Radio-Canada (public)", GOV, "https://www.cbc.ca/webfeed/rss/rss-topstories", RSS, "", ""),
    ("news", "ABC News (Australia)", "ABC (public broadcaster)", GOV, "https://www.abc.net.au/news/feed/51120/rss.xml", RSS, "", ""),
    ("news", "New York Times home", "The New York Times", CO, "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml", RSS, "", ""),
    ("news", "Times of India", "Times Internet", CO, "https://timesofindia.indiatimes.com/rssfeedstopstories.cms", RSS, "", ""),
    ("news", "Ars Technica", "Condé Nast", CO, "https://feeds.arstechnica.com/arstechnica/index", RSS, "", ""),
    ("news", "The Verge", "Vox Media", CO, "https://www.theverge.com/rss/index.xml", ATOM, "", ""),
    ("news", "NASA news", "NASA", GOV, "https://www.nasa.gov/news-release/feed/", RSS, "", ""),
    ("news", "WHO news", "World Health Organization", GOV, "https://www.who.int/rss-feeds/news-english.xml", RSS, "", ""),
    ("news", "ScienceDaily", "ScienceDaily", CO, "https://www.sciencedaily.com/rss/all.xml", RSS, "", ""),
    ("news", "Nature", "Springer Nature", CO, "https://www.nature.com/nature.rss", has("<rdf:RDF"), "", ""),
    ("news", "Hacker News top", "Y Combinator", CO, "https://hacker-news.firebaseio.com/v0/topstories.json", nonempty_list, "", "tech news"),
    ("news", "Hacker News search (Algolia)", "Algolia", CO, "https://hn.algolia.com/api/v1/search?tags=front_page", has("hits"), "", ""),
    ("news", "Google News RSS", "Google", CO, "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en", RSS,
     "links go through Google tracking redirects", ""),
    ("news", "Reddit worldnews JSON", "Reddit", CO, "https://www.reddit.com/r/worldnews/top.json?limit=1", has("data"),
     "blocks automated readers", ""),
    # ---- search
    ("search", "DuckDuckGo HTML", "DuckDuckGo", CO, "https://html.duckduckgo.com/html/?q=boiling+point", has("result__a"), "", "web search"),
    ("search", "Mojeek", "Mojeek", CO, "https://www.mojeek.com/search?q=boiling+point", has("results-standard"), "", ""),
    ("search", "Marginalia (public key)", "Marginalia (open source, personal)", HOBBY,
     "https://api.marginalia.nu/public/search/boiling%20point", has("results"), "", ""),
    # ---- health, food, science and public data
    ("public data", "World Bank indicators", "World Bank", GOV,
     "https://api.worldbank.org/v2/country/GB/indicator/SP.POP.TOTL?format=json&per_page=1", nonempty_list, "", "country statistics"),
    ("public data", "Eurostat", "European Commission", GOV,
     "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/tps00001?format=JSON&geo=FR", has("value"), "", ""),
    ("public data", "data.gov catalogue", "US Government (GSA)", GOV, "https://catalog.data.gov/api/3/action/package_search?rows=1",
     has("result"), "", ""),
    ("public data", "EU open data portal", "Publications Office of the EU", GOV,
     "https://data.europa.eu/api/hub/search/search?q=climate&limit=1", has("result"), "", ""),
    ("public data", "UK ONS datasets", "UK Office for National Statistics", GOV, "https://api.beta.ons.gov.uk/v1/datasets?limit=1", has("items"), "", ""),
    ("public data", "Data USA", "Datawheel", CO, "https://datausa.io/api/data?drilldowns=Nation&measures=Population", has("data"), "", ""),
    ("public data", "UK Police forces", "UK Home Office", GOV, "https://data.police.uk/api/forces", nonempty_list, "", ""),
    ("health", "openFDA drug labels", "US Food and Drug Administration", GOV, "https://api.fda.gov/drug/label.json?limit=1", has("results"), "", ""),
    ("health", "RxNorm drugs", "US National Library of Medicine", GOV, "https://rxnav.nlm.nih.gov/REST/drugs.json?name=aspirin", has("drugGroup"), "", ""),
    ("health", "WHO Global Health Observatory", "World Health Organization", GOV, "https://ghoapi.azureedge.net/api/Dimension", has("value"), "", ""),
    ("health", "disease.sh", "disease.sh (open source, community)", HOBBY, "https://disease.sh/v3/covid-19/all", has("cases"), "", ""),
    ("food", "Open Food Facts", "Open Food Facts (nonprofit)", OPEN, "https://world.openfoodfacts.org/api/v2/product/737628064502.json",
     has("product"), "", "food by barcode"),
    ("food", "TheMealDB (test key)", "TheMealDB", HOBBY, "https://www.themealdb.com/api/json/v1/1/search.php?s=Arrabiata", has("meals"), "", ""),
    ("food", "TheCocktailDB (test key)", "TheCocktailDB", HOBBY, "https://www.thecocktaildb.com/api/json/v1/1/search.php?s=margarita",
     has("drinks"), "", ""),
    ("food", "UPCitemdb trial", "UPCitemdb", CO, "https://api.upcitemdb.com/prod/trial/lookup?upc=012993441012", has("items"), "", ""),
    ("space", "Launch Library 2", "The Space Devs (open source)", OPEN, "https://ll.thespacedevs.com/2.2.0/launch/upcoming/?limit=1",
     has("results"), "", ""),
    ("space", "SpaceX API", "r/SpaceX (community)", HOBBY, "https://api.spacexdata.com/v4/launches/latest", has("name"), "", ""),
    # ---- software and security
    ("software", "endoflife.date", "endoflife.date (open source)", OPEN, "https://endoflife.date/api/python.json", nonempty_list, "",
     "is my software still supported"),
    ("software", "PyPI package", "Python Software Foundation", OPEN, "https://pypi.org/pypi/requests/json", has("info"), "", ""),
    ("software", "npm registry", "GitHub (npm)", CO, "https://registry.npmjs.org/express/latest", has("version"), "", ""),
    ("software", "crates.io", "Rust Foundation", OPEN, "https://crates.io/api/v1/crates/serde", has("crate"), "", ""),
    ("software", "Homebrew formulae", "Homebrew (open source)", OPEN, "https://formulae.brew.sh/api/formula/wget.json", has("name"), "", ""),
    ("software", "Flathub", "Flathub (open source)", OPEN, "https://flathub.org/api/v2/appstream/org.gimp.GIMP", has("name"), "", ""),
    ("software", "GitHub repository", "GitHub", CO, "https://api.github.com/repos/python/cpython", has("full_name"), "", ""),
    ("security", "Pwned Passwords (k-anonymity)", "Have I Been Pwned", CO, "https://api.pwnedpasswords.com/range/21BD1", has(":"),
     "", "leaked password check (only 5 characters of a hash leave)"),
    ("security", "OSV vulnerabilities", "Google (open source)", OPEN, "https://api.osv.dev/v1/vulns/OSV-2020-111", has("id"), "", ""),
    ("security", "CISA known exploited", "US CISA", GOV,
     "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", has("vulnerabilities"), "", ""),
    ("security", "NVD CVE", "US NIST", GOV, "https://services.nvd.nist.gov/rest/json/cves/2.0?resultsPerPage=1", has("vulnerabilities"), "", ""),
    # ---- media and fun
    ("media", "iTunes search", "Apple", CO, "https://itunes.apple.com/search?term=beatles&limit=1", has("results"), "", ""),
    ("media", "MusicBrainz", "MetaBrainz Foundation", OPEN, "https://musicbrainz.org/ws/2/artist/?query=beatles&fmt=json&limit=1",
     has("artists"), "", ""),
    ("media", "Deezer search", "Deezer", CO, "https://api.deezer.com/search?q=beatles&limit=1", has("data"), "", ""),
    ("media", "Radio Browser", "Radio Browser (open source, community)", HOBBY,
     "https://de1.api.radio-browser.info/json/stations/search?name=bbc&limit=1", nonempty_list, "", ""),
    ("media", "TVMaze", "TVMaze", CO, "https://api.tvmaze.com/search/shows?q=girls", nonempty_list, "", ""),
    ("media", "Lorem Picsum", "Picsum (personal project)", HOBBY, "https://picsum.photos/v2/list?limit=1", nonempty_list, "", ""),
    ("games", "PokeAPI", "PokeAPI (open source)", OPEN, "https://pokeapi.co/api/v2/pokemon/ditto", has("name"), "", ""),
    ("games", "Open5e", "Open5e (open source)", OPEN, "https://api.open5e.com/v1/monsters/?limit=1", has("results"), "", ""),
    ("games", "CheapShark", "CheapShark", CO, "https://www.cheapshark.com/api/1.0/deals?pageSize=1", nonempty_list, "", ""),
    ("games", "FreeToGame", "FreeToGame", CO, "https://www.freetogame.com/api/games", nonempty_list, "", ""),
    ("games", "Chess.com player", "Chess.com", CO, "https://api.chess.com/pub/player/hikaru", has("username"), "", ""),
    ("games", "Lichess user", "Lichess (nonprofit)", OPEN, "https://lichess.org/api/user/DrNykterstein", has("id"), "", ""),
    ("games", "TheSportsDB (test key)", "TheSportsDB", HOBBY, "https://www.thesportsdb.com/api/v1/json/3/searchteams.php?t=Arsenal",
     has("teams"), "", ""),
    ("fun", "JokeAPI (safe mode)", "Sv443 (personal project)", HOBBY, "https://v2.jokeapi.dev/joke/Any?safe-mode", has("type"), "", ""),
    ("fun", "Official Joke API", "personal project", HOBBY, "https://official-joke-api.appspot.com/random_joke", has("setup"), "", ""),
    ("fun", "Advice Slip", "personal project", HOBBY, "https://api.adviceslip.com/advice", has("slip"), "", ""),
    ("fun", "Cat facts", "personal project", HOBBY, "https://catfact.ninja/fact", has("fact"), "", ""),
    ("fun", "Dog CEO", "personal project", HOBBY, "https://dog.ceo/api/breeds/image/random", has("message"), "", ""),
    ("fun", "ZenQuotes", "ZenQuotes", HOBBY, "https://zenquotes.io/api/random", nonempty_list, "", ""),
    ("fun", "Quotable", "personal project", HOBBY, "https://api.quotable.io/random", has("content"), "", ""),
    ("fun", "Agify (age from a name)", "Demografix", CO, "https://api.agify.io?name=michael", has("age"), "guesses about people from their names", ""),
    ("fun", "Numbers API (HTTPS)", "personal project", HOBBY, "https://numbersapi.com/42?json", has("text"), "HTTP only", ""),
    ("utility", "QR code server", "goQR.me", CO, "https://api.qrserver.com/v1/create-qr-code/?data=hello&size=100x100", lambda b: True,
     "sends your text to a third party (Atlas can make QR codes itself)", ""),
    ("utility", "httpbin", "Postman (open source)", CO, "https://httpbin.org/get", has("url"), "", ""),
    ("utility", "Piston code runner", "Engineer Man (community)", HOBBY, "https://emkc.org/api/v2/piston/runtimes", nonempty_list,
     "runs your code on someone else's server", ""),
    # ---- more national weather and hazard services
    ("weather", "Hong Kong Observatory", "Hong Kong Observatory", GOV,
     "https://data.weather.gov.hk/weatherAPI/opendata/weather.php?dataType=rhrread&lang=en", has("temperature"), "", ""),
    ("weather", "Singapore air temperature", "Singapore Government (data.gov.sg)", GOV,
     "https://api.data.gov.sg/v1/environment/air-temperature", has("items"), "", ""),
    ("weather", "Japan Meteorological Agency (Tokyo)", "Japan Meteorological Agency", GOV,
     "https://www.jma.go.jp/bosai/forecast/data/forecast/130000.json", nonempty_list, "", ""),
    ("weather", "NOAA space weather scales", "NOAA Space Weather Prediction Center", GOV,
     "https://services.swpc.noaa.gov/products/noaa-scales.json", has("0"), "", ""),
    ("weather", "UK flood warnings", "UK Environment Agency", GOV, "https://environment.data.gov.uk/flood-monitoring/id/floods",
     has("items"), "", ""),
    ("weather", "Open-Meteo historical weather", "Open-Meteo (open source)", OPEN,
     "https://archive-api.open-meteo.com/v1/archive?latitude=51.5&longitude=-0.12&start_date=2025-01-01&end_date=2025-01-02&daily=temperature_2m_max",
     has("daily"), "", ""),
    ("weather", "Open-Meteo marine", "Open-Meteo (open source)", OPEN,
     "https://marine-api.open-meteo.com/v1/marine?latitude=54.54&longitude=10.23&current=wave_height", has("current"), "", ""),
    ("weather", "OpenAQ (no key)", "OpenAQ (nonprofit)", OPEN, "https://api.openaq.org/v3/locations?limit=1", has("results"), "", ""),
    ("places", "OpenTopoData elevation", "OpenTopoData (open source)", OPEN,
     "https://api.opentopodata.org/v1/srtm90m?locations=57.688709,11.976404", has("results"), "", ""),
    ("places", "Overpass (OpenStreetMap) status", "OpenStreetMap community (FOSSGIS)", OPEN, "https://overpass-api.de/api/status",
     has("Connected as"), "", ""),
    ("places", "MBTA (Boston transit)", "Massachusetts Bay Transportation Authority", GOV,
     "https://api-v3.mbta.com/routes?filter[type]=1", has("data"), "", ""),
    ("places", "Wikivoyage travel guide", "Wikimedia Foundation", WIKI, "https://en.wikivoyage.org/api/rest_v1/page/summary/Paris",
     has("extract"), "", "travel guides"),
    # ---- more money, from central banks and treasuries
    ("money", "Bank of Canada Valet", "Bank of Canada", GOV,
     "https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json?recent=1", has("observations"), "", ""),
    ("money", "US Treasury exchange rates", "US Department of the Treasury", GOV,
     "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/rates_of_exchange?page[size]=1",
     has("data"), "", ""),
    ("money", "Czech National Bank daily rates", "Czech National Bank", GOV,
     "https://www.cnb.cz/en/financial-markets/foreign-exchange-market/central-bank-exchange-rate-fixing/central-bank-exchange-rate-fixing/daily.txt",
     has("|"), "", ""),
    ("money", "Norges Bank exchange rates", "Norges Bank", GOV,
     "https://data.norges-bank.no/api/data/EXR/B.USD.NOK.SP?lastNObservations=1&format=sdmx-json", has("data"), "", ""),
    # ---- more knowledge
    ("knowledge", "Wikipedia summary (German)", "Wikimedia Foundation", WIKI,
     "https://de.wikipedia.org/api/rest_v1/page/summary/Berlin", has("extract"), "", "encyclopedia in other languages"),
    ("knowledge", "Wikipedia summary (French)", "Wikimedia Foundation", WIKI,
     "https://fr.wikipedia.org/api/rest_v1/page/summary/Paris", has("extract"), "", "encyclopedia in other languages"),
    ("knowledge", "Wikipedia summary (Spanish)", "Wikimedia Foundation", WIKI,
     "https://es.wikipedia.org/api/rest_v1/page/summary/Madrid", has("extract"), "", "encyclopedia in other languages"),
    ("knowledge", "Wikipedia summary (Japanese)", "Wikimedia Foundation", WIKI,
     "https://ja.wikipedia.org/api/rest_v1/page/summary/%E6%9D%B1%E4%BA%AC", has("extract"), "", "encyclopedia in other languages"),
    ("knowledge", "Wikiquote search", "Wikimedia Foundation", WIKI,
     "https://en.wikiquote.org/w/api.php?action=query&list=search&srsearch=Einstein&format=json&srlimit=1", has("query"), "", ""),
    ("knowledge", "Wayback Machine availability", "Internet Archive", OPEN,
     "https://archive.org/wayback/available?url=example.com", has("archived_snapshots"), "", "read pages that are gone"),
    ("knowledge", "Internet Archive search", "Internet Archive", OPEN,
     "https://archive.org/advancedsearch.php?q=moon&fl[]=identifier&rows=1&output=json", has("response"), "", ""),
    ("knowledge", "NASA image library", "NASA", GOV, "https://images-api.nasa.gov/search?q=moon&page_size=1", has("collection"), "", ""),
    ("knowledge", "NASA exoplanet archive", "NASA / Caltech IPAC", GOV,
     "https://exoplanetarchive.ipac.caltech.edu/TAP/sync?query=select+top+1+pl_name+from+ps&format=json", nonempty_list, "", ""),
    ("knowledge", "V&A collections", "Victoria and Albert Museum", GOV,
     "https://api.vam.ac.uk/v2/objects/search?q=teapot&page_size=1", has("records"), "", ""),
    ("knowledge", "Le Systeme Solaire", "personal project", HOBBY, "https://api.le-systeme-solaire.net/rest/bodies/terre",
     has("englishName"), "", ""),
    ("health", "ClinicalTrials.gov", "US National Library of Medicine", GOV,
     "https://clinicaltrials.gov/api/v2/studies?query.term=asthma&pageSize=1", has("studies"), "", ""),
    ("words", "Urban Dictionary", "Urban Dictionary", CO, "https://api.urbandictionary.com/v0/define?term=yeet", has("list"),
     "unmoderated, often offensive content", ""),
    # ---- is it down? service status pages (useful when an AI brain does not answer)
    ("status", "Anthropic (Claude) status", "Anthropic", CO, "https://status.anthropic.com/api/v2/status.json", has("status"), "",
     "is Claude down"),
    ("status", "OpenAI status", "OpenAI", CO, "https://status.openai.com/api/v2/status.json", has("status"), "", "is OpenAI down"),
    ("status", "GitHub status", "GitHub", CO, "https://www.githubstatus.com/api/v2/status.json", has("status"), "", "is GitHub down"),
    ("status", "Cloudflare status", "Cloudflare", CO, "https://www.cloudflarestatus.com/api/v2/status.json", has("status"), "", ""),
    ("status", "Discord status", "Discord", CO, "https://discordstatus.com/api/v2/status.json", has("status"), "", ""),
    ("status", "Groq status", "Groq", CO, "https://groqstatus.com/api/v2/status.json", has("status"), "", "is Groq down"),
    ("status", "OpenRouter status", "OpenRouter", CO, "https://status.openrouter.ai/api/v2/status.json", has("status"), "", ""),
    ("status", "Dropbox status", "Dropbox", CO, "https://status.dropbox.com/api/v2/status.json", has("status"), "", ""),
    ("status", "Zoom status", "Zoom", CO, "https://status.zoom.us/api/v2/status.json", has("status"), "", ""),
    # ---- more software registries
    ("software", "Node.js releases", "OpenJS Foundation", OPEN, "https://nodejs.org/dist/index.json", nonempty_list, "", ""),
    ("software", "Docker Hub tags", "Docker", CO, "https://hub.docker.com/v2/repositories/library/python/tags?page_size=1",
     has("results"), "", ""),
    ("software", "Packagist", "Packagist (open source)", OPEN, "https://repo.packagist.org/p2/monolog/monolog.json", has("packages"), "", ""),
    ("software", "RubyGems", "Ruby Central", OPEN, "https://rubygems.org/api/v1/gems/rails.json", has("name"), "", ""),
    ("software", "Maven Central search", "Sonatype", CO, "https://search.maven.org/solrsearch/select?q=g:junit&rows=1&wt=json",
     has("response"), "", ""),
    ("software", "NuGet", "Microsoft (.NET Foundation)", CO, "https://api.nuget.org/v3/index.json", has("resources"), "", ""),
    ("security", "crt.sh certificate log", "Sectigo (crt.sh)", CO, "https://crt.sh/?q=example.com&output=json", nonempty_list, "", ""),
    # ---- more news, by topic
    ("news", "BBC technology", "BBC", CO, "https://feeds.bbci.co.uk/news/technology/rss.xml", RSS, "", "tech news"),
    ("news", "BBC science", "BBC", CO, "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", RSS, "", "science news"),
    ("news", "BBC business", "BBC", CO, "https://feeds.bbci.co.uk/news/business/rss.xml", RSS, "", "business news"),
    ("news", "NPR world", "NPR", OPEN, "https://feeds.npr.org/1004/rss.xml", RSS, "", ""),
    ("news", "NPR technology", "NPR", OPEN, "https://feeds.npr.org/1019/rss.xml", RSS, "", ""),
    ("news", "The Guardian (technology)", "Guardian News & Media", CO, "https://www.theguardian.com/uk/technology/rss", RSS, "", ""),
    ("news", "ECB press releases", "European Central Bank", GOV, "https://www.ecb.europa.eu/rss/press.html", RSS, "", ""),
    ("news", "Wikinews", "Wikimedia Foundation", WIKI,
     "https://en.wikinews.org/w/api.php?action=query&list=recentchanges&rclimit=1&format=json", has("query"), "", ""),
    ("search", "Wikipedia full-text search (action API)", "Wikimedia Foundation", WIKI,
     "https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=boiling+point&format=json&srlimit=1",
     has("query"), "", "web search backup"),
]


async def probe(client: httpx.AsyncClient, c: tuple) -> dict[str, Any]:
    cat, name, operator, trust, url, check, privacy, use = c
    t0 = time.monotonic()
    out = {"category": cat, "name": name, "operator": operator, "trust": trust, "url": url, "privacy": privacy,
           "use": use, "https": url.startswith("https://"), "status": None, "ok": False, "ms": None, "problem": ""}
    try:
        r = await client.get(url)
        out["status"], out["ms"] = r.status_code, round((time.monotonic() - t0) * 1000)
        if r.status_code != 200:
            out["problem"] = f"HTTP {r.status_code}"
            return out
        ctype = r.headers.get("content-type", "")
        try:
            body = r.json() if "json" in ctype or r.text[:1] in "[{" else r.text
        except ValueError:
            body = r.text
        out["ok"] = bool(check(body))
        if not out["ok"]:
            out["problem"] = "the answer was not what it should be"
    except httpx.HTTPError as exc:
        out["problem"] = type(exc).__name__
        out["ms"] = round((time.monotonic() - t0) * 1000)
    return out


def verdict(r: dict[str, Any]) -> str:
    if not r["https"]:
        return "unsafe: not HTTPS"
    if r["privacy"]:
        return f"not used: {r['privacy']}"
    if r["trust"] not in TRUSTED:
        return "not used: a personal project, no guarantee it stays up or stays honest"
    if not r["ok"]:
        return f"not used now: {r['problem']}"
    return "safe"


async def main() -> int:
    sem = asyncio.Semaphore(12)
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers={"User-Agent": UA, "Accept": "*/*"}) as client:
        async def one(c):
            async with sem:
                return await probe(client, c)
        results = await asyncio.gather(*(one(c) for c in CANDIDATES))
    for r in results:
        r["verdict"] = verdict(r)
    safe = [r for r in results if r["verdict"] == "safe"]
    print(f"{len(results)} free public APIs surveyed live: {sum(r['ok'] for r in results)} answered correctly, "
          f"{len(safe)} safe to use (HTTPS, no key, trusted operator, nothing privacy-sensitive sent).")
    for cat in sorted({r["category"] for r in results}):
        rows = [r for r in results if r["category"] == cat]
        print(f"\n## {cat}: {sum(r['verdict'] == 'safe' for r in rows)} safe of {len(rows)}")
        for r in rows:
            mark = "SAFE" if r["verdict"] == "safe" else ("ok  " if r["ok"] else "FAIL")
            print(f"  {mark} {r['name']} ({r['operator']}, {r['trust']}) {r['ms']} ms: {r['verdict']}"
                  + (f" [Atlas: {r['use']}]" if r["use"] else ""))
    used_but_down = [r for r in results if r["use"] and r["verdict"] != "safe" and r["trust"] in TRUSTED and not r["privacy"]]
    if used_but_down:
        print("\nSources Atlas uses that did not answer correctly now (their backups take over):")
        for r in used_but_down:
            print(f"  {r['name']}: {r['problem']}")
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
