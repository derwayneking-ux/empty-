"""An offline knowledge library: encyclopedia articles kept on this computer, to read and search with no internet.

Save a topic and Atlas downloads the whole Wikipedia article as plain text (or, if that fails, its summary from the
backup source). Every encyclopedia lookup is also kept, in short. With no internet, the encyclopedia answers from
the library, and says so. Everything is in Atlas's data folder (library/), one file per article.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from . import sources
from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

MAX_TEXT = 200_000
MAX_ARTICLES = 500


def library_dir() -> Path:
    from .config import data_dir

    d = data_dir() / "library"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file(title: str) -> Path:
    return library_dir() / ((re.sub(r"[^\w -]", "", title).strip()[:80].replace(" ", "_") or "article") + ".json")


def keep(title: str, text: str, url: str, source: str, full: bool) -> dict[str, Any]:
    """Put an article in the library (a full one is never replaced by a summary)."""
    from .config import write_private

    f = _file(title)
    if f.exists() and not full:
        try:
            if json.loads(f.read_text(encoding="utf-8")).get("full"):
                return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    item = {"title": title, "text": text[:MAX_TEXT], "url": url, "source": source, "full": full, "saved": time.time()}
    write_private(f, json.dumps(item, ensure_ascii=False))
    files = sorted(library_dir().glob("*.json"), key=lambda p: p.stat().st_mtime)
    for old in files[:-MAX_ARTICLES]:
        old.unlink(missing_ok=True)
    return item


def articles() -> list[dict[str, Any]]:
    out = []
    for f in library_dir().glob("*.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def search(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Articles that best match the words, each with the best passage."""
    words = [w for w in re.findall(r"[a-z0-9]{3,}", query.lower())]
    if not words:
        return []
    hits = []
    for a in articles():
        title, text = a["title"].lower(), a["text"].lower()
        score = sum(5 for w in words if w in title) + sum(min(text.count(w), 20) for w in words)
        if score:
            paras = [p for p in re.split(r"\n\s*\n|\n(?==)", a["text"]) if p.strip()]
            best = max(paras or [a["text"]], key=lambda p: sum(p.lower().count(w) for w in words))
            hits.append({"score": score, "title": a["title"], "passage": best.strip()[:1200], "url": a["url"],
                         "full": a.get("full", False)})
    return sorted(hits, key=lambda h: -h["score"])[:limit]


async def _wikipedia_full(client, topic: str, lang: str = "en") -> dict[str, str]:
    s = await sources._json(client, f"https://{lang}.wikipedia.org/w/rest.php/v1/search/page", q=topic, limit=1)
    page = (s.get("pages") or [{}])[0]
    if not page.get("key"):
        raise sources.SourceError("no article")
    r = await sources._json(client, f"https://{lang}.wikipedia.org/w/api.php", action="query", prop="extracts",
                            explaintext="1", titles=page.get("title") or page["key"], format="json", redirects="1")
    pages = list((r.get("query") or {}).get("pages", {}).values())
    if not pages or not pages[0].get("extract"):
        raise sources.SourceError("an empty article")
    title = pages[0].get("title", page["key"])
    return {"title": title, "text": pages[0]["extract"],
            "url": f"https://{lang}.wikipedia.org/wiki/{title.replace(' ', '_')}", "full": True}


async def _summary(client, topic: str, lang: str = "en") -> dict[str, Any]:
    r, _ = await sources.first_answer(sources.ENCYCLOPEDIA, client, topic=topic, lang=lang)
    return {**r, "full": False}


FULL = [sources.Source("Wikipedia (whole article)", _wikipedia_full), sources.Source("encyclopedia summary", _summary)]


def build_library_tools() -> dict[str, Tool]:
    s = {"type": "string"}

    async def save(a):
        topic = " ".join(str(a.get("topic") or "").split())[:200]
        if not topic:
            raise ToolError("Which topic should Atlas keep for offline reading?")
        r, by = await sources.first_answer(FULL, topic=topic, lang="en")
        item = keep(r["title"], r["text"], r["url"], by, bool(r.get("full")))
        words = len(item["text"].split())
        return ToolResult(True, f"Kept for offline reading: {item['title']} ({words:,} words, from {by}). "
                          f"Search it any time, even with no internet. Source: {item['url']}")

    async def find(a):
        hits = search(str(a.get("query") or ""))
        if not hits:
            n = len(articles())
            return ToolResult(True, f"Nothing in the offline library matches ({n} article{'s' if n != 1 else ''} kept)."
                              + (" Save a topic with library_save while online." if not n else ""))
        text = "\n\n".join(f"{h['title']} ({h['url']}):\n{h['passage']}" for h in hits)
        return ToolResult(True, wrap_untrusted("offline library", text).render())

    async def lst(a):
        items = sorted(articles(), key=lambda x: x["title"].lower())
        return ToolResult(True, "\n".join(f"- {x['title']} ({'whole article' if x.get('full') else 'summary'}, "
                                          f"{len(x['text'].split()):,} words)" for x in items) or "The offline library is empty.")

    return {
        "library_save": Tool("library_save", "Keep a topic's whole encyclopedia article on this computer, to read and "
                             "search later with no internet.", _obj({"topic": s}, ["topic"]), lambda a: Risk.EXTERNAL, save),
        "library_search": Tool("library_search", "Search the offline library (articles kept on this computer); works "
                               "with no internet.", _obj({"query": s}, ["query"]), lambda a: Risk.READ, find),
        "library_list": Tool("library_list", "What is in the offline library.", _obj({}, []), lambda a: Risk.READ, lst),
    }
