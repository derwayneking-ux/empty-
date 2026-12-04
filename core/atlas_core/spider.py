"""Web Spider: answer a question from the web, not just open a page.

One call does what a careful person does: search several places, open the most promising pages (a few at a time),
keep the paragraphs that actually answer the question, follow a link or two when the answer isn't there yet, and hand
the brain short numbered passages to answer from, each with its address and date. The brain then writes a direct
answer and cites [n]; the Citation Checker checks each [n] against the page it came from.

Manners: robots.txt is respected, each site is asked at most once a second, at most two pages per site and at most
12 pages per question are read, nothing on this computer or the home network is ever fetched (Reader's check), and
page text is always wrapped as untrusted content.

Search: DuckDuckGo's HTML page, then Bing, plus Wikipedia's own search, all without keys or accounts. If every
search page refuses (captcha, network rule), Atlas's own browser runs the search instead.
"""

from __future__ import annotations

import asyncio
import base64
import html as _html
import math
import re
import time
import urllib.robotparser
from collections import Counter
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qs, quote_plus, urljoin, urlparse

import httpx

from .security import wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj
from .security import Risk
from .tools.reading import HONEST_UA, Reader, _public

MAX_PAGES = 12
PER_SITE = 2
PASSAGE = 700
BUDGET = 6000  # characters of passages handed to the brain (Groq's free minute budget is small)
SITE_GAP = 1.0
SKIP_HOSTS = ("facebook.com", "instagram.com", "pinterest.", "tiktok.com", "x.com", "twitter.com", "linkedin.com",
              "accounts.google", "login.", "duckduckgo.com", "bing.com", "google.com/search", "youtube.com/results")
STOP = set("""a an the and or of to in on for at by with from is are was were be been being it its this that these those
what which who whom whose when where why how do does did can could should would will shall may might must i you he she we
they me my your our their there here about into than then so if not no yes as up out over under also just more most
please tell give show find me any some much many""".split())

SearchFn = Callable[[str], Awaitable[list[dict[str, str]]]]


def words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9][a-z0-9'.-]*[a-z0-9]|[a-z0-9]", s.lower()) if w not in STOP]


def _host(u: str) -> str:
    return (urlparse(u).hostname or "").removeprefix("www.")


def clean_url(u: str) -> str:
    """The address without tracking parameters (utm_..., fbclid, gclid)."""
    p = urlparse(u)
    q = "&".join(x for x in p.query.split("&") if x and not x.startswith(("utm_", "fbclid", "gclid")))
    return p._replace(query=q).geturl()


def norm_url(u: str) -> str:
    p = urlparse(u)
    q = "&".join(x for x in p.query.split("&") if x and not x.startswith(("utm_", "fbclid", "gclid", "ref=")))
    return f"{(p.hostname or '').removeprefix('www.')}{p.path.rstrip('/')}{'?' + q if q else ''}".lower()


# ----------------------------------------------------------------------------- search result pages
def parse_ddg(page: str) -> list[dict[str, str]]:
    out = []
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)', page, re.S):
        href, title, rest = m.group(1), m.group(2), m.group(3)
        href = _html.unescape(href)
        if "uddg=" in href:
            href = parse_qs(urlparse(href if "://" in href else "https:" + href).query).get("uddg", [""])[0]
        if not href.startswith("http") or "duckduckgo.com/y.js" in href:
            continue
        snip = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', rest, re.S)
        out.append({"url": href, "title": _strip(title), "snippet": _strip(snip.group(1)) if snip else ""})
    return out


def _bing_url(href: str) -> str:
    if "bing.com/ck/a" in href:
        u = parse_qs(urlparse(href).query).get("u", [""])[0]
        if u.startswith("a1"):
            try:
                return base64.urlsafe_b64decode(u[2:] + "=" * (-len(u[2:]) % 4)).decode()
            except (ValueError, UnicodeDecodeError):
                return ""
    return href


def parse_bing(page: str) -> list[dict[str, str]]:
    out = []
    for m in re.finditer(r'<li class="b_algo"(.*?)</li>', page, re.S):
        block = m.group(1)
        a = re.search(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not a:
            continue
        url = _bing_url(_html.unescape(a.group(1)))
        if not url.startswith("http"):
            continue
        p = re.search(r"<p[^>]*>(.*?)</p>", block, re.S)
        out.append({"url": url, "title": _strip(a.group(2)), "snippet": _strip(p.group(1)) if p else ""})
    return out


def _strip(s: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


# ----------------------------------------------------------------------------- passages and ranking
def passages(text: str, size: int = PASSAGE) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=## )", text) if len(p.strip()) > 30]
    out, cur = [], ""
    for p in paras:
        if len(p) > size * 1.6:  # a wall of text: cut on sentences, and never let it swallow the next paragraph
            if cur.strip():
                out.append(cur.strip())
            cur = ""
            for s in re.split(r"(?<=[.!?])\s+", p):
                if len(cur) + len(s) > size and cur:
                    out.append(cur.strip())
                    cur = ""
                cur += s + " "
            if cur.strip():
                out.append(cur.strip())
            cur = ""
            continue
        if len(cur) + len(p) > size and cur:
            out.append(cur.strip())
            cur = ""
        cur += p + "\n"
    if cur.strip():
        out.append(cur.strip())
    return out


class Ranker:
    """BM25 over the passages of the pages read for one question."""

    def __init__(self, question: str, docs: list[str]):
        self.q = Counter(words(question))
        self.docs = [Counter(words(d)) for d in docs]
        self.n = len(docs) or 1
        self.avg = sum(sum(d.values()) for d in self.docs) / self.n or 1
        self.df = Counter(w for d in self.docs for w in d)
        self.wants_number = bool(re.search(r"\b(how (many|much|long|far|old|tall|big)|when|what year|price|cost|population|rate|percent)\b",
                                           question, re.I))

    def coverage(self, raw: str) -> float:
        """Share of the question's words found in the best single sentence (or two neighbouring sentences)."""
        if not self.q:
            return 0.0
        sents = [set(words(x)) for x in re.split(r"(?<=[.!?])\s+|\n", raw) if x.strip()]
        best = 0
        for i, w in enumerate(sents):
            pair = w | (sents[i + 1] if i + 1 < len(sents) else set())
            best = max(best, sum(1 for q in self.q if q in pair))
        return best / len(self.q)

    def score(self, i: int, raw: str) -> float:
        d, length, s = self.docs[i], sum(self.docs[i].values()) or 1, 0.0
        for w in self.q:
            f = d.get(w, 0)
            if not f:
                continue
            idf = math.log(1 + (self.n - self.df[w] + 0.5) / (self.df[w] + 0.5))
            s += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * length / self.avg))
        s *= 0.5 + self.coverage(raw)  # the question's words together in one sentence beat repeats across a page
        if self.wants_number and re.search(r"\d", raw):
            s *= 1.25
        return s


# ----------------------------------------------------------------------------- the spider
class Spider:
    def __init__(self, reader: Reader | None = None, transport: httpx.AsyncBaseTransport | None = None,
                 browser_search: SearchFn | None = None, site_gap: float = SITE_GAP, robots: bool = True):
        self.reader = reader or Reader(transport=transport)
        self.transport = transport if transport is not None else self.reader.transport
        self.browser_search = browser_search
        self.site_gap = site_gap
        self.check_robots = robots
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last: dict[str, float] = {}
        self._site_lock: dict[str, asyncio.Lock] = {}

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(10, read=15), follow_redirects=True, transport=self.transport,
                                 headers={"user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                          "(KHTML, like Gecko) Chrome/130.0 Safari/537.36", "accept-language": "en-GB,en;q=0.9"})

    # -- search
    async def _ddg(self, c: httpx.AsyncClient, q: str) -> list[dict[str, str]]:
        r = await c.post("https://html.duckduckgo.com/html/", data={"q": q})
        return parse_ddg(r.text) if r.status_code == 200 else []

    async def _bing(self, c: httpx.AsyncClient, q: str) -> list[dict[str, str]]:
        r = await c.get(f"https://www.bing.com/search?q={quote_plus(q)}&setlang=en")
        return parse_bing(r.text) if r.status_code == 200 else []

    async def _wiki(self, c: httpx.AsyncClient, q: str) -> list[dict[str, str]]:
        r = await c.get("https://en.wikipedia.org/w/api.php", params={"action": "query", "list": "search", "srsearch": q,
                                                                     "format": "json", "srlimit": "2"},
                        headers={"user-agent": HONEST_UA})
        if r.status_code != 200:
            return []
        hits = (r.json().get("query") or {}).get("search") or []
        return [{"url": "https://en.wikipedia.org/wiki/" + quote_plus(h["title"].replace(" ", "_")), "title": h["title"],
                 "snippet": _strip(h.get("snippet", ""))} for h in hits]

    async def search(self, q: str) -> tuple[list[dict[str, str]], list[str]]:
        """Results from every engine that answers, best first, and the engines that didn't."""
        failed: list[str] = []
        async with self._client() as c:
            async def run(name, fn):
                try:
                    got = await fn(c, q)
                    if not got:
                        failed.append(name)
                    return got
                except (httpx.HTTPError, ValueError) as exc:
                    failed.append(f"{name} ({type(exc).__name__})")
                    return []
            ddg, bing, wiki = await asyncio.gather(run("DuckDuckGo", self._ddg), run("Bing", self._bing), run("Wikipedia", self._wiki))
        web = _interleave(ddg, bing)
        if not web and self.browser_search is not None:
            try:
                web = await self.browser_search(q)
            except Exception as exc:  # noqa: BLE001 - one more engine that failed
                failed.append(f"Atlas's browser ({type(exc).__name__})")
        # Wikipedia goes in second place: reliable for facts, rarely the newest.
        return (web[:1] + wiki[:1] + web[1:] + wiki[1:]) if web else wiki, failed

    # -- manners
    async def allowed(self, c: httpx.AsyncClient, url: str) -> bool:
        if not self.check_robots:
            return True
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if getattr(self.reader, "check_host", False) and p.hostname and not _public(p.hostname):
            return False  # a search result on the home network: don't even ask it for robots.txt
        if base not in self._robots:
            rp: urllib.robotparser.RobotFileParser | None = urllib.robotparser.RobotFileParser()
            try:
                r = await c.get(base + "/robots.txt", timeout=5)
                if r.status_code in (401, 403):
                    rp.disallow_all = True  # type: ignore[union-attr]
                elif r.status_code >= 400:
                    rp = None  # no robots file: everything is allowed
                else:
                    rp.parse(r.text.splitlines())  # type: ignore[union-attr]
            except httpx.HTTPError:
                rp = None
            self._robots[base] = rp
        rp = self._robots[base]
        return rp is None or rp.can_fetch("Atlas-desktop", url)

    async def _polite_read(self, c: httpx.AsyncClient, url: str) -> dict[str, Any]:
        host = _host(url)
        lock = self._site_lock.setdefault(host, asyncio.Lock())
        async with lock:
            wait = self._last.get(host, 0) + self.site_gap - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                return await self.reader.read(url)
            finally:
                self._last[host] = time.monotonic()

    # -- the whole job
    async def research(self, question: str, queries: list[str] | None = None, max_pages: int = 6,
                       follow: bool = True) -> dict[str, Any]:
        question = question.strip()
        if not question:
            raise ToolError("Say what to find out.")
        max_pages = max(2, min(int(max_pages or 6), MAX_PAGES))
        qs = list(dict.fromkeys([question, *[q.strip() for q in (queries or []) if q and q.strip()]]))[:3]
        found = await asyncio.gather(*(self.search(q) for q in qs))
        results = _interleave(*[r for r, _ in found])
        failed_engines = sorted({e for _, f in found for e in f})
        snippets = {norm_url(r["url"]): r for r in results}
        picked, per_site, skipped = [], Counter(), []
        for r in results:
            r = {**r, "url": clean_url(r["url"])}
            u, h = r["url"], _host(r["url"])
            if any(s in u for s in SKIP_HOSTS) or norm_url(u) in {norm_url(p["url"]) for p in picked}:
                continue
            if per_site[h] >= PER_SITE:
                continue
            per_site[h] += 1
            picked.append(r)
        pages, errors = [], []
        async with self._client() as c:
            pages, errors, skipped = await self._read_all(c, picked[:max_pages], pages, errors, skipped)
            ranked = self._rank(question, pages)
            # Not answered yet when no passage has most of the question's words together: follow links.
            rk = Ranker(question, [])
            weak = not ranked or max(rk.coverage(t) for _, _, t in ranked[:5]) < 0.7
            if follow and weak and pages and len(pages) < MAX_PAGES:
                more = self._follow_links(question, pages, {norm_url(p["url"]) for p in pages} | {norm_url(r["url"]) for r in picked})
                if more:
                    pages, errors, skipped = await self._read_all(c, more[:3], pages, errors, skipped, followed=True)
                    ranked = self._rank(question, pages)
        chosen = self._choose(ranked)
        n_of: dict[str, int] = {}
        sources = []
        for _, p, _ in chosen:
            if p["url"] not in n_of:
                n_of[p["url"]] = len(n_of) + 1
                sources.append({"n": n_of[p["url"]], "url": p["url"], "title": p.get("title") or _host(p["url"]),
                                "published": p.get("published", ""), "followed": p.get("followed", False), "read": True})
        if not chosen:  # nothing read: hand over what the search pages said, clearly marked
            for r in results[:5]:
                if r.get("snippet"):
                    sources.append({"n": len(sources) + 1, "url": r["url"], "title": r["title"], "published": "",
                                    "read": False, "snippet": r["snippet"]})
        return {"question": question, "queries": qs, "sources": sources,
                "passages": [{"n": n_of[p["url"]], "text": t} for _, p, t in chosen],
                "read": len(pages), "errors": errors, "skipped": skipped, "engines_failed": failed_engines,
                "searched": len(results), "snippets": len(snippets), "at": time.strftime("%Y-%m-%d %H:%M")}

    async def _read_all(self, c, picks, pages, errors, skipped, followed=False):
        sem = asyncio.Semaphore(4)

        async def one(r):
            async with sem:
                if not await self.allowed(c, r["url"]):
                    skipped.append({"url": r["url"], "why": "the site's robots.txt asks automatic readers not to"})
                    return
                try:
                    got = await self._polite_read(c, r["url"])
                except ToolError as exc:
                    errors.append({"url": r["url"], "why": str(exc)[:160]})
                    return
                if got.get("kind") == "page" and len(got.get("text", "").split()) < 40:
                    errors.append({"url": r["url"], "why": "almost no readable text (the page may need a browser or a login)"})
                    return
                got["followed"] = followed
                pages.append(got)

        await asyncio.gather(*(one(r) for r in picks))
        return pages, errors, skipped

    def _rank(self, question: str, pages: list[dict[str, Any]]) -> list[tuple[float, dict[str, Any], str]]:
        items = [(p, t) for p in pages for t in passages(_without_link_lines(p))]
        if not items:
            return []
        rk = Ranker(question, [f"{p.get('title', '')} {t}" for p, t in items])

        def about(p: dict[str, Any]) -> float:
            # A page whose title or address names what the question is about (httpx, a person, a place) is the
            # right page; generic pages that merely share common words are not.
            head = set(words(f"{p.get('title', '')} {urlparse(p['url']).path.replace('/', ' ').replace('-', ' ')} {_host(p['url'])}"))
            named = [w for w in rk.q if w in head and len(w) > 2]
            return 1.0 + 0.6 * min(2, len(named))

        boost = {id(p): about(p) for p in pages}
        scored = [(rk.score(i, t) * boost[id(p)], p, t) for i, (p, t) in enumerate(items)]
        return sorted([x for x in scored if x[0] > 0], key=lambda x: -x[0])

    @staticmethod
    def _choose(ranked):
        chosen, per_page, total, seen = [], Counter(), 0, set()
        for s, p, t in ranked:
            key = re.sub(r"\W+", "", t.lower())[:160]
            if per_page[p["url"]] >= 3 or key in seen:
                continue
            if total + len(t) > BUDGET and chosen:
                continue
            chosen.append((s, p, t))
            per_page[p["url"]] += 1
            seen.add(key)
            total += len(t)
            if len(chosen) >= 10:
                break
        return chosen

    @staticmethod
    def _follow_links(question: str, pages: list[dict[str, Any]], known: set[str]) -> list[dict[str, str]]:
        q = set(words(question))
        cands = []
        for p in pages:
            for href, text in p.get("links") or []:
                u = urljoin(p["url"], href).split("#")[0]
                if not u.startswith("http") or norm_url(u) in known or any(s in u for s in SKIP_HOSTS):
                    continue
                hit = len(q & set(words(text + " " + urlparse(u).path.replace("-", " ").replace("/", " "))))
                if hit:
                    cands.append((hit + (0.5 if _host(u) == _host(p["url"]) else 0), {"url": u, "title": text, "snippet": ""}))
                    known.add(norm_url(u))
        return [c for _, c in sorted(cands, key=lambda x: -x[0])]


def _without_link_lines(p: dict[str, Any]) -> str:
    """Page text minus lines that are only a link (menus, 'related articles'): a link to the answer isn't the answer."""
    anchors = {re.sub(r"\s+", " ", t).strip().lower() for _, t in p.get("links") or [] if t.strip()}
    keep = [ln for ln in (p.get("text") or "").split("\n") if ln.strip().lstrip("#* -").strip().lower() not in anchors]
    return "\n".join(keep)


def _interleave(*lists: list[dict[str, str]]) -> list[dict[str, str]]:
    out, seen = [], set()
    for i in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if i < len(x) and norm_url(x[i]["url"]) not in seen:
                seen.add(norm_url(x[i]["url"]))
                out.append(x[i])
    return out


def render(r: dict[str, Any]) -> str:
    """What the brain sees: instructions, then numbered sources each with their passages (wrapped as untrusted)."""
    head = [f"Web research for: {r['question']}",
            f"Searched {', '.join(repr(q) for q in r['queries'])}; read {r['read']} pages at {r['at']}."]
    if r["errors"]:
        head.append("Couldn't read: " + "; ".join(f"{_host(e['url'])} ({e['why']})" for e in r["errors"][:5]) + ".")
    if r["skipped"]:
        head.append("Skipped (robots.txt): " + ", ".join(_host(s["url"]) for s in r["skipped"][:5]) + ".")
    if r["engines_failed"]:
        head.append("Search engines that gave nothing: " + ", ".join(r["engines_failed"]) + ".")
    if r["passages"]:
        head.append("Answer the user's question DIRECTLY in your own words from these passages (don't just point to a page). "
                    "Put [n] after each fact. If sources disagree, say so and give both. If the passages don't answer it, "
                    "say exactly what is missing and run web_research again with better queries. End with the sources "
                    "you used as '[n] title - address'.")
    elif r["sources"]:
        head.append("No page could be read, only search-result snippets (below). Say that clearly; don't present "
                    "snippets as checked facts.")
    else:
        head.append("Nothing was found. Say so, and try different queries or the browser.")
    body = []
    for s in r["sources"]:
        date = f" (published {s['published'][:10]})" if s.get("published") else ""
        tag = " (found by following a link)" if s.get("followed") else "" if s.get("read") else " (search snippet only, page not read)"
        body.append(f"=== [{s['n']}] {s['title']}{date}{tag} - {s['url']}")
        texts = [p["text"] for p in r["passages"] if p["n"] == s["n"]] or ([s["snippet"]] if s.get("snippet") else [])
        body.append(wrap_untrusted(s["url"], "\n...\n".join(texts)).render())
    return "\n".join(head) + "\n\n" + "\n".join(body)


def build_spider_tools(spider: Spider) -> dict[str, Tool]:
    async def run(a: dict[str, Any]) -> ToolResult:
        r = await spider.research(str(a.get("question") or ""), a.get("queries") if isinstance(a.get("queries"), list) else None,
                                  int(a.get("max_pages") or 6))
        ok = bool(r["passages"] or r["sources"])
        return ToolResult(ok, render(r), {"sources": r["sources"], "read": r["read"], "errors": r["errors"],
                                          "untrusted": True, "url": r["sources"][0]["url"] if r["sources"] else None})

    return {"web_research": Tool(
        "web_research",
        "Find the answer to any question on the web: searches several engines and Wikipedia, reads the best pages, "
        "follows links when needed, and returns the relevant passages with numbered sources and dates. Use it FIRST "
        "for facts, news, how-to, people, places, prices or anything you aren't sure of, then answer directly with [n] "
        "citations. Use the browser tools only for pages that need clicking, forms or a login.",
        _obj({"question": {"type": "string", "description": "The user's question, in full"},
              "queries": {"type": "array", "items": {"type": "string"}, "description": "Up to 2 extra search phrasings"},
              "max_pages": {"type": "integer", "description": "Pages to read, 2-12 (default 6)"}}, ["question"]),
        lambda a: Risk.READ, run, "web")}
