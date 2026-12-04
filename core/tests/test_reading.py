"""Reading a web page or a YouTube video's captions (recorded responses; no internet needed)."""

import json

import httpx
import pytest

from atlas_core.tools import ToolError
from atlas_core.tools.reading import Reader, build_reading_tools, caption_text, page_text, pick_track, youtube_id

ARTICLE = """<!doctype html><html><head><title>Ignored</title><meta property="og:title" content="Rain due on Friday">
<meta name="description" content="Weather for the week"><script>var x = 'ignore me';</script></head><body>
<nav>Home | News | Sport</nav><header>Site header</header>
<article><h1>Rain due on Friday</h1>""" + "".join(f"<p>Paragraph {i} about the weather in Port of Spain, with enough words to count as the story.</p>" for i in range(8)) + """
</article><aside>Related: cats</aside><footer>Copyright</footer></body></html>"""

PLAYER = {"videoDetails": {"title": "How tides work", "author": "Sea Lab", "lengthSeconds": "312", "shortDescription": "Tides explained."},
          "captions": {"playerCaptionsTracklistRenderer": {"captionTracks": [
              {"baseUrl": "https://www.youtube.com/api/timedtext?v=abcdefghijk&lang=es", "languageCode": "es"},
              {"baseUrl": "https://www.youtube.com/api/timedtext?v=abcdefghijk&lang=en&kind=asr", "languageCode": "en", "kind": "asr"},
              {"baseUrl": "https://www.youtube.com/api/timedtext?v=abcdefghijk&amp;lang=en", "languageCode": "en"}]}}}
WATCH = f"<html><script>var ytInitialPlayerResponse = {json.dumps(PLAYER)};var meta = {{}};</script></html>"
CAPTIONS = '<?xml version="1.0"?><transcript><text start="0" dur="2">The moon pulls</text><text start="2" dur="2">on the sea &amp;amp; the land.</text></transcript>'


def handler(req: httpx.Request) -> httpx.Response:
    u = str(req.url)
    if "example.com/story" in u:
        return httpx.Response(200, text=ARTICLE, headers={"content-type": "text/html; charset=utf-8"})
    if "example.com/report.pdf" in u:
        return httpx.Response(200, content=b"%PDF-1.4", headers={"content-type": "application/pdf"})
    if "example.com/missing" in u:
        return httpx.Response(404, text="no")
    if "/watch" in u:
        vid = req.url.params.get("v")
        page = WATCH if vid == "abcdefghijk" else WATCH.replace('"captions"', '"nocaptions"')
        return httpx.Response(200, text=page, headers={"content-type": "text/html"})
    if "timedtext" in u:
        assert req.url.params.get("lang") == "en" and "kind" not in req.url.params  # the hand-written English track
        return httpx.Response(200, text=CAPTIONS, headers={"content-type": "text/xml"})
    return httpx.Response(500)


@pytest.fixture
def reader():
    return Reader(transport=httpx.MockTransport(handler), check_host=False)


def test_page_text_keeps_the_story_and_drops_the_chrome():
    out = page_text(ARTICLE)
    assert out["title"] == "Rain due on Friday" and out["description"] == "Weather for the week"
    assert "Paragraph 7" in out["text"] and "Rain due on Friday" in out["text"]
    for junk in ("ignore me", "Home | News", "Site header", "Related: cats", "Copyright"):
        assert junk not in out["text"]


def test_youtube_links_and_captions():
    for link in ("https://www.youtube.com/watch?v=abcdefghijk&t=30", "youtu.be/abcdefghijk", "https://m.youtube.com/shorts/abcdefghijk",
                 "https://www.youtube.com/embed/abcdefghijk"):
        assert youtube_id(link) == "abcdefghijk"
    assert youtube_id("https://www.youtube.com/@sealab") is None and youtube_id("https://example.com/watch?v=abcdefghijk") is None
    assert pick_track([{"languageCode": "en", "kind": "asr"}, {"languageCode": "en-GB"}])["languageCode"] == "en-GB"
    assert caption_text(CAPTIONS) == "The moon pulls on the sea & the land."
    assert caption_text(json.dumps({"events": [{"segs": [{"utf8": "Hello"}, {"utf8": " there"}]}, {"segs": [{"utf8": "\n"}]}]})) == "Hello there"


async def test_read_page_video_and_failures(reader):
    page = await reader.read("example.com/story")
    assert page["kind"] == "page" and page["words"] > 80 and not page["cut"]
    vid = await reader.read("https://youtu.be/abcdefghijk")
    assert vid["title"] == "How tides work" and vid["channel"] == "Sea Lab" and vid["minutes"] == 5.2
    assert vid["text"] == "The moon pulls on the sea & the land." and vid["captions"] == "en"
    bare = await reader.read("https://www.youtube.com/watch?v=zzzzzzzzzzz")
    assert bare["text"] == "" and "no captions" in bare["note"]
    for bad, msg in (("https://example.com/report.pdf", "not a web page"), ("https://example.com/missing", "404"),
                     ("ftp://example.com/x", "http")):
        with pytest.raises(ToolError, match=msg):
            await reader.read(bad)


async def test_tool_wraps_content_as_untrusted_and_refuses_local_addresses(reader):
    tool = build_reading_tools(reader)["read_link"]
    r = await tool.run({"url": "https://youtu.be/abcdefghijk"})
    assert r.ok and r.output.startswith("YouTube video: How tides work by Sea Lab") and "<untrusted_content" in r.output
    assert r.data["untrusted"] and "text" not in r.data
    strict = Reader(transport=httpx.MockTransport(handler))
    for local in ("http://127.0.0.1:8765/api/health", "http://localhost/", "http://192.168.1.1/"):
        with pytest.raises(ToolError, match="this computer or the home network"):
            await strict.read(local)


async def test_a_site_that_refuses_a_browser_name_is_asked_again_honestly():
    seen = []

    def picky(req: httpx.Request) -> httpx.Response:
        ua = req.headers.get("user-agent", "")
        seen.append(ua)
        if ua.startswith("Mozilla"):
            return httpx.Response(403, text="Please set a user-agent that identifies your tool")
        return httpx.Response(200, text=ARTICLE, headers={"content-type": "text/html"})

    out = await Reader(transport=httpx.MockTransport(picky), check_host=False).read("https://picky.example/wiki/Scarlet_ibis")
    assert "Paragraph 3" in out["text"]
    assert len(seen) == 2 and seen[1].startswith("Atlas-desktop/")


async def test_wikipedia_articles_are_read_through_its_api():
    seen = []

    def wiki(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        if "/w/api.php" in req.url.path:
            assert req.headers["user-agent"].startswith("Atlas-desktop/")
            return httpx.Response(200, json={"query": {"pages": {"9": {"title": "Scarlet ibis", "touched": "2026-11-20T01:00:00Z",
                                  "extract": "The scarlet ibis is a bird.\n\n== Distribution ==\nIt lives in Trinidad."}}}})
        return httpx.Response(403, text="Please set a user-agent")

    out = await Reader(transport=httpx.MockTransport(wiki), check_host=False).read("https://en.wikipedia.org/wiki/Scarlet_ibis")
    assert out["title"] == "Scarlet ibis" and "## Distribution" in out["text"] and "Trinidad" in out["text"]
    assert all("/w/api.php" in u for u in seen)


async def test_a_second_refusal_is_reported_not_looped():
    calls = []

    def never(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(403, text="no")

    with pytest.raises(ToolError, match="403"):
        await Reader(transport=httpx.MockTransport(never), check_host=False).read("https://example.org/x")
    assert len(calls) == 2


async def test_a_redirect_to_the_home_network_is_stopped_before_it_is_requested():
    """Found while reviewing the open-source Jarvis assistant (28 Nov): Atlas checked only where a redirect ended
    up, after it had already asked the home-network address for the page."""
    asked = []

    def hop(req: httpx.Request) -> httpx.Response:
        asked.append(str(req.url))
        if req.url.host == "93.184.215.14":  # a public address, so no DNS is needed in the test
            return httpx.Response(302, headers={"location": "http://192.168.1.1/admin"})
        return httpx.Response(200, text=ARTICLE, headers={"content-type": "text/html"})

    with pytest.raises(ToolError, match="this computer or the home network"):
        await Reader(transport=httpx.MockTransport(hop)).read("http://93.184.215.14/go")
    assert asked == ["http://93.184.215.14/go"]


def test_only_open_internet_addresses_count_as_public():
    import ipaddress

    from atlas_core.tools.reading import _public_ip
    for local in ("127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.100.1.1", "0.0.0.0",
                  "::1", "fd00::1", "fe80::1", "::ffff:127.0.0.1", "::ffff:192.168.0.1", "64:ff9b::7f00:1", "224.0.0.1"):
        assert not _public_ip(ipaddress.ip_address(local)), local
    for public in ("8.8.8.8", "93.184.215.14", "2606:4700:4700::1111", "64:ff9b::808:808"):
        assert _public_ip(ipaddress.ip_address(public)), public


async def test_the_spider_does_not_ask_a_home_network_result_for_robots_txt():
    from atlas_core.spider import Spider
    asked = []

    def any_site(req: httpx.Request) -> httpx.Response:
        asked.append(str(req.url))
        return httpx.Response(200, text="User-agent: *\nAllow: /")

    t = httpx.MockTransport(any_site)
    spider = Spider(Reader(transport=t), transport=t, site_gap=0)
    async with httpx.AsyncClient(transport=t) as c:
        assert not await spider.allowed(c, "http://192.168.1.1/page")
    assert asked == []


class _Chunks(httpx.AsyncByteStream):
    def __init__(self, raw: bytes, size: int = 65536):
        self.raw, self.size = raw, size

    async def __aiter__(self):
        for i in range(0, len(self.raw), self.size):
            yield self.raw[i:i + self.size]


def _gzip_stream(data_chunks, wbits=31) -> bytes:
    import zlib
    c = zlib.compressobj(9, zlib.DEFLATED, wbits)
    return b"".join([c.compress(x) for x in data_chunks] + [c.flush()])


async def test_a_gzip_bomb_is_read_without_blowing_up_memory():
    import tracemalloc
    raw = _gzip_stream([b"\0" * (1 << 24)] * 32)  # half a gigabyte inside about half a megabyte
    reader = Reader(transport=httpx.MockTransport(lambda req: httpx.Response(
        200, stream=_Chunks(raw), headers={"content-type": "text/plain", "content-encoding": "gzip"})), check_host=False)
    tracemalloc.start()
    out = await reader.read("https://bomb.example/x")
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert out["cut"] and len(out["text"]) == 24_000
    assert peak < 30_000_000, peak  # it was about 255 MB before


async def test_gzipped_and_deflated_pages_still_read_normally():
    import zlib
    page = ARTICLE.encode()
    for enc, raw in (("gzip", _gzip_stream([page])), ("deflate", zlib.compress(page)),
                     ("deflate", _gzip_stream([page], wbits=-15))):  # some servers send raw deflate
        reader = Reader(transport=httpx.MockTransport(lambda req, raw=raw, enc=enc: httpx.Response(
            200, stream=_Chunks(raw, 7), headers={"content-type": "text/html", "content-encoding": enc})), check_host=False)
        out = await reader.read("https://example.org/a")
        assert "Paragraph 7 about the weather in Port of Spain" in out["text"], enc


async def test_the_connection_goes_to_the_checked_address_not_a_second_lookup(monkeypatch):
    """DNS rebinding: the name must not be looked up again when connecting."""
    import asyncio

    import httpcore

    from atlas_core.tools.reading import _PublicOnlyBackend
    dialled = []

    class Inner(httpcore.AsyncNetworkBackend):
        async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
            dialled.append(host)
            raise httpcore.ConnectError("test stops here")

        async def sleep(self, seconds):
            pass

    answers = {"public.example": ["93.184.215.14"], "rebind.example": ["93.184.215.14", "192.168.1.1"]}

    async def fake_lookup(host, port, type=0):
        return [(2, 1, 6, "", (ip, port)) for ip in answers[host]]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_lookup)
    backend = _PublicOnlyBackend(Inner())
    with pytest.raises(httpcore.ConnectError, match="test stops here"):
        await backend.connect_tcp("public.example", 443)
    assert dialled == ["93.184.215.14"]  # the checked number, not the name
    with pytest.raises(httpcore.ConnectError, match="not an open-internet address"):
        await backend.connect_tcp("rebind.example", 443)
    assert dialled == ["93.184.215.14"]


def test_the_real_reader_uses_the_checked_connection(monkeypatch):
    from atlas_core.tools.reading import _PublicOnlyBackend
    for var in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy", "all_proxy"):
        monkeypatch.delenv(var, raising=False)
    c = Reader()._client()
    assert isinstance(c._transport._pool._network_backend, _PublicOnlyBackend)
