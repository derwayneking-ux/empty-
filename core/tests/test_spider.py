"""Web Spider. The search engines and sites are SIMULATED (httpx MockTransport with realistic pages): this container's
network rules block search engines, so nothing here reaches the real web."""

import base64
import json

import httpx

from atlas_core import citecheck
from atlas_core.spider import Spider, build_spider_tools, parse_bing, parse_ddg, render
from atlas_core.tools.reading import Reader
from atlas_core.providers.scripted import reply

FILLER = " ".join(f"Port of Spain has many shops, parks and restaurants along street number {i}." for i in range(40))


def page(title, body, links="", date=""):
    meta = f'<meta property="article:published_time" content="{date}">' if date else ""
    return (f"<html><head><title>{title}</title>{meta}</head><body><nav>Menu Home About</nav><article><h1>{title}</h1>"
            f"<p>{FILLER}</p><p>{body}</p>{links}<p>{FILLER}</p></article><footer>Copyright</footer></body></html>")


def ddg_html(results):
    return "".join(f'<div class="result"><a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg={httpx.URL(u)}&amp;rut=x">{t}</a>'
                   f'<a class="result__snippet" href="#">{s}</a></div>' for u, t, s in results)


def bing_html(results):
    def ck(u):
        return "https://www.bing.com/ck/a?!&amp;&amp;p=abc&amp;u=a1" + base64.urlsafe_b64encode(u.encode()).decode().rstrip("=") + "&amp;ntb=1"
    return "<ol>" + "".join(f'<li class="b_algo"><h2><a href="{ck(u)}">{t}</a></h2><div class="b_caption"><p>{s}</p></div></li>'
                            for u, t, s in results) + "</ol>"


SITES = {
    "https://ferries.example/robots.txt": (200, "User-agent: *\nDisallow: /private/\n"),
    "https://ferries.example/schedule": (200, page("Inter-island ferry schedule",
                                                   "The fast ferry from Port of Spain to Scarborough takes about 2.5 hours. "
                                                   "Sailings leave at 6:30 am and 4:00 pm daily.", date="2026-10-02T08:00:00Z")),
    "https://ferries.example/private/fares": (200, page("Fares", "Secret fares.")),
    "https://travel.example/robots.txt": (404, ""),
    "https://travel.example/tobago": (200, page("Tobago travel guide", "Tobago can be reached by plane or by ferry. The flight is 25 minutes.",
                                               links='<ul><li><a href="/tobago/ferry-crossing-time">Ferry crossing time to Scarborough</a></li>'
                                                     '<li><a href="/hotels">Hotels</a></li></ul>')),
    "https://travel.example/tobago/ferry-crossing-time": (200, page("Ferry crossing", "The ferry crossing between Port of Spain and Scarborough "
                                                                                      "takes 2 hours 30 minutes on the fast boat.")),
    "https://gone.example/robots.txt": (404, ""),
    "https://gone.example/old": (404, "Not found"),
}


def transport(ddg=None, bing=None, wiki=None, sites=None, seen=None):
    sites = {**SITES, **(sites or {})}

    def handle(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if seen is not None:
            seen.append(url)
        if url.startswith("https://html.duckduckgo.com/html"):
            return httpx.Response(200, text=ddg_html(ddg or [])) if ddg is not None else httpx.Response(202, text="captcha")
        if url.startswith("https://www.bing.com/search"):
            return httpx.Response(200, text=bing_html(bing or [])) if bing is not None else httpx.Response(403)
        if url.startswith("https://en.wikipedia.org/w/api.php") and "extracts" in url:
            return httpx.Response(200, json={"query": {"pages": {"1": {"title": "Scarborough, Tobago", "touched": "2026-11-01T00:00:00Z",
                                  "extract": FILLER + "\n\n== Transport ==\nScarborough is the capital of Tobago, reached by ferry from Port of Spain."}}}})
        if url.startswith("https://en.wikipedia.org/w/api.php"):
            return httpx.Response(200, json={"query": {"search": wiki or []}})
        if url.startswith("https://en.wikipedia.org/wiki/"):
            return httpx.Response(403, text="Please set a user-agent")  # as Wikipedia answered on GitHub's Windows machine
        base = url.split("?")[0]
        if base in sites:
            code, body = sites[base]
            return httpx.Response(code, text=body, headers={"content-type": "text/html" if "robots" not in url else "text/plain"})
        if url.endswith("/robots.txt"):
            return httpx.Response(404)
        return httpx.Response(404, text="nope")

    return httpx.MockTransport(handle)


def spider(t, **kw):
    return Spider(Reader(transport=t, check_host=False), transport=t, site_gap=0, **kw)


def test_search_pages_are_parsed():
    d = parse_ddg(ddg_html([("https://a.example/x?y=1", "A <b>title</b>", "Snip &amp; more")]))
    assert d == [{"url": "https://a.example/x?y=1", "title": "A title", "snippet": "Snip & more"}]
    b = parse_bing(bing_html([("https://b.example/page", "B title", "B snippet")]))
    assert b == [{"url": "https://b.example/page", "title": "B title", "snippet": "B snippet"}]


async def test_answers_from_the_right_paragraph_and_keeps_its_manners():
    seen = []
    t = transport(
        ddg=[("https://www.facebook.com/ferry", "Ferry on Facebook", ""),
             ("https://ferries.example/schedule", "Ferry schedule", "Ferry times"),
             ("https://ferries.example/private/fares", "Fares", ""),
             ("https://gone.example/old", "Old page", "")],
        bing=[("https://ferries.example/schedule?utm_source=bing", "Ferry schedule", "dup")],
        wiki=[{"title": "Scarborough, Tobago", "snippet": "capital"}], seen=seen)
    r = await spider(t).research("How long is the ferry from Port of Spain to Scarborough?")
    urls = [s["url"] for s in r["sources"]]
    assert urls[0] == "https://ferries.example/schedule"
    assert "2.5 hours" in r["passages"][0]["text"]
    wiki = [x for x in r["sources"] if "wikipedia" in x["url"]]
    assert wiki and wiki[0]["title"] == "Scarborough, Tobago"  # read through Wikipedia's API, not the refused page
    assert all("facebook" not in u for u in seen)  # login-wall sites are never fetched
    assert [s["url"] for s in r["skipped"]] == ["https://ferries.example/private/fares"]  # robots.txt respected
    assert "https://ferries.example/private/fares" not in seen
    assert any(e["url"] == "https://gone.example/old" for e in r["errors"])
    assert seen.count("https://ferries.example/schedule") == 1  # the utm_ duplicate wasn't read again
    assert r["sources"][0]["published"].startswith("2026-10-02")
    assert sum(len(p["text"]) for p in r["passages"]) <= 6000 + 700  # small enough for Groq's free minute budget
    assert not any("shops, parks and restaurants" in p["text"] and "ferry" not in p["text"].lower() for p in r["passages"][:2])


async def test_follows_a_link_when_the_first_pages_dont_answer():
    t = transport(ddg=[("https://travel.example/tobago", "Tobago guide", "")], bing=[])
    r = await spider(t).research("ferry crossing time Port of Spain to Scarborough")
    followed = [s for s in r["sources"] if s.get("followed")]
    assert followed and followed[0]["url"] == "https://travel.example/tobago/ferry-crossing-time"
    assert any("2 hours 30 minutes" in p["text"] for p in r["passages"])


async def test_uses_atlas_browser_when_every_search_page_refuses():
    calls = []

    async def browser_search(q):
        calls.append(q)
        return [{"url": "https://ferries.example/schedule", "title": "Ferry schedule", "snippet": ""}]

    r = await spider(transport(ddg=None, bing=None), browser_search=browser_search).research("ferry time to Scarborough")
    assert calls and r["sources"][0]["url"] == "https://ferries.example/schedule"
    assert {"DuckDuckGo", "Bing"} <= set(r["engines_failed"])


async def test_render_numbers_sources_and_citation_checker_reads_each_one_separately():
    t = transport(ddg=[("https://ferries.example/schedule", "Ferry schedule", ""), ("https://travel.example/tobago", "Guide", "")], bing=[])
    r = await spider(t).research("How long is the ferry from Port of Spain to Scarborough?", follow=False)
    text = render(r)
    assert "=== [1] Inter-island ferry schedule (published 2026-10-02) - https://ferries.example/schedule" in text
    assert "<untrusted_content" in text and "Answer the user's question DIRECTLY" in text
    pages = citecheck.page_texts([{"role": "tool", "content": text}])
    assert "2.5 hours" in pages["ferries.example/schedule"] and "2.5 hours" not in pages.get("travel.example/tobago", "")


async def test_nothing_readable_is_said_plainly():
    t = transport(ddg=[("https://gone.example/old", "Old", "The ferry takes three hours, says an old snippet")], bing=[])
    r = await spider(t).research("ferry time to Scarborough", follow=False)
    assert r["passages"] == [] and r["sources"][0]["read"] is False
    assert "only search-result snippets" in render(r)


async def test_a_spoken_question_gets_a_direct_answer_not_a_page(make_engine, scripted):
    eng = make_engine()
    t = transport(ddg=[("https://ferries.example/schedule", "Ferry schedule", "")], bing=[])
    eng.tools.update(build_spider_tools(spider(t)))
    scripted.push(
        reply("", [("web_research", {"question": "how long is the ferry to Tobago"})]),
        reply("About two and a half hours on the fast ferry from Port of Spain to Scarborough [1].\n\n[1] Inter-island ferry schedule - https://ferries.example/schedule"),
    )
    run = await eng.wait(eng.submit("how long is the ferry to Tobago", mode="fast"))
    assert run["status"] == "completed" and "two and a half hours" in run["result"]
    assert "web_research" in scripted.calls[0]["tools"]  # offered for every question
    tool_msg = [m for m in scripted.calls[1]["messages"] if m["role"] == "tool"][0]["content"]
    assert "2.5 hours" in tool_msg
    assert any(s["url"] == "https://ferries.example/schedule" for s in run["state"].get("sources", []))
