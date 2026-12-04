"""Game-dev tool finder and technology map.

tools.json merges two CC0 lists: awesome-GameDev-tool (1,000+ tools in 24 sections with OSS/FREE/FREEMIUM/PAID/WEB/AI
tags) and awesome-game-development-tools (GitHub repos with licence and last-commit dates). techmap.json is the
topic tree of GameDevMind-EN (MIT, Gong Lei). Both are built by core/scripts/build_gamedev_data.py.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent.parent / "data" / "gamedev"
_WORD = re.compile(r"[a-z0-9+#]+")
# Words people use that the lists spell differently; each also keeps its own spelling.
_SYNONYMS = {"sfx": ["sound"], "music": ["audio"], "audio": ["sound"], "modelling": ["modeling"], "opensource": ["oss"],
             "tile": ["tilemap"], "tiles": ["tilemap"], "multiplayer": ["network"], "netcode": ["network"],
             "online": ["network"], "vfx": ["particle", "fx"], "shader": ["render"], "shaders": ["render"],
             "graphics": ["render"], "gui": ["ui"]}
_ENDINGS = ("ing", "ed", "es", "s")


@lru_cache(maxsize=1)
def load_tools() -> dict[str, Any]:
    return json.loads((DATA / "tools.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_map() -> dict[str, Any]:
    return json.loads((DATA / "techmap.json").read_text(encoding="utf-8"))


def categories() -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for t in load_tools()["tools"]:
        counts[t["category"]] = counts.get(t["category"], 0) + 1
    return [{"name": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]


def _stem(word: str) -> str:
    """Cut one common English ending, so 'networking', 'networks' and 'network' find each other (matching is by
    substring, so the stem 'network' still finds 'networking' in a title)."""
    for end in _ENDINGS:
        if word.endswith(end) and len(word) - len(end) >= 4 and not word.endswith("ss"):
            return word[: -len(end)]
    return word


def _has(word: str, text: str, tokens: set[str]) -> bool:
    """Short words (ai, ui, 2d) must be a whole word: 'ai' should not match 'maintain'. Longer ones match inside a
    word, so 'network' finds 'networking'."""
    return word in tokens if len(word) <= 3 else word in text


def _tokens(text: str) -> set[str]:
    return {_stem(w) for w in _WORD.findall(text)}


def _words(text: str) -> list[str]:
    return [w for w, _ in _terms(text)]


def _terms(text: str) -> list[tuple[str, float]]:
    """Query words as (stem, weight): the user's own words count fully, synonyms added for them count half."""
    out: dict[str, float] = {}
    for w in _WORD.findall(text.lower()):
        for v, wt in [(w, 1.0), *((x, 0.5) for x in _SYNONYMS.get(w, []))]:
            v = _stem(v)
            out[v] = max(out.get(v, 0.0), wt)
    return list(out.items())


def search_tools(query: str = "", category: str = "", tags: list[str] | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """Rank tools by how many query words appear in the name (most), the section or the description.
    Tags filter (all must match): OSS, FREE, FREEMIUM, PAID, WEB, AI. 'FREE' also accepts open-source tools."""
    want = [(w, wt) for w, wt in _terms(query) if len(w) > 1]
    need = [t.upper() for t in (tags or []) if t]
    cat = category.strip().lower()
    scored = []
    for t in load_tools()["tools"]:
        if cat and cat not in t["category"].lower() and cat not in (t.get("subcategory") or "").lower():
            continue
        have = set(t.get("tags") or [])
        if need and not all(n in have or (n == "FREE" and "OSS" in have) for n in need):
            continue
        if not want:
            scored.append((0.0, t))
            continue
        name = t["name"].lower()
        section = f"{t['category']} {t.get('subcategory', '')}".lower()
        desc = t["description"].lower()
        tagset = {x.lower() for x in have}
        score = 0.0
        for w, wt in want:
            if _has(w, name, _tokens(name)):
                score += 5 * wt
            if _has(w, section, _tokens(section)):
                score += 3 * wt
            if _has(w, desc, _tokens(desc)):
                score += 1.5 * wt
            if w in tagset:
                score += 2 * wt
        if score:
            if t.get("repo"):
                score += 0.5  # has a known repository, licence and activity date
            scored.append((score, t))
    scored.sort(key=lambda x: (-x[0], x[1]["name"].lower()))
    return [t for _, t in scored[: max(1, min(limit, 100))]]


def format_tool(t: dict[str, Any]) -> str:
    bits = [f"{t['name']} - {t['description']}", f"  {t['url']}"]
    meta = [", ".join(t.get("tags") or [])]
    if t.get("license") and t["license"] != "NOASSERTION":
        meta.append(f"licence {t['license']}")
    if t.get("last_commit"):
        meta.append(f"last commit {t['last_commit']}")
    meta.append(f"{t['category']}{' / ' + t['subcategory'] if t.get('subcategory') else ''}")
    bits.append("  " + "; ".join(m for m in meta if m))
    return "\n".join(bits)


# --------------------------------------------------------------------------- technology map


def _clean(title: str) -> str:
    return re.sub(r"^\d+(\.\d+)*\.?\s*", "", title).strip()


def find_topic(query: str) -> tuple[dict[str, Any], list[str]] | None:
    """The best-matching topic in the map and its path from the root."""
    root = load_map()["root"]
    terms = _terms(query)
    want = [w for w, _ in terms]
    if not want:
        return root, [root["title"]]
    best: tuple[float, dict[str, Any], list[str]] | None = None

    def walk(n: dict[str, Any], path: list[str]) -> None:
        nonlocal best
        here = path + [n["title"]]
        title = _clean(n["title"]).lower()
        note = (n.get("note") or "").lower()
        tt, nt = _tokens(title), _tokens(note)
        # Many leaves in the map are whole sentences of explanation; a heading that names the topic should win.
        heading = len(title.split()) <= 6
        score = sum((3 if heading else 1) * wt for w, wt in terms if _has(w, title, tt))
        score += sum(wt for w, wt in terms if _has(w, note, nt))
        if score:
            score += min(len(n.get("children", [])), 10) * 0.1  # prefer topics with something under them
            if heading and len(here) <= 4 and set(_words(title)) <= set(want):
                score += 2  # a main heading that is just what was asked for ('UI', 'Physics')
            score -= 0.01 * len(here)  # and, between equals, the broader topic
            if best is None or score > best[0]:
                best = (score, n, here)
        for c in n.get("children", []):
            walk(c, here)

    walk(root, [])
    return (best[1], best[2]) if best else None


def render_topic(node: dict[str, Any], depth: int = 3, max_lines: int = 120) -> str:
    lines: list[str] = []

    def walk(n: dict[str, Any], d: int) -> None:
        if len(lines) >= max_lines:
            return
        text = "  " * d + "- " + _clean(n["title"]) if d else _clean(n["title"])
        if n.get("note"):
            text += f" ({n['note'][:160]})"
        if n.get("link"):
            text += f" <{n['link']}>"
        lines.append(text)
        if d < depth:
            for c in n.get("children", []):
                walk(c, d + 1)

    walk(node, 0)
    if len(lines) >= max_lines:
        lines.append("  ... (more below; ask about a narrower topic)")
    return "\n".join(lines)


def map_outline(node: dict[str, Any] | None = None, depth: int = 2) -> dict[str, Any]:
    """The map for the desktop page: titles and children down to depth, with each node's size."""
    node = node or load_map()["root"]

    def size(n: dict[str, Any]) -> int:
        return 1 + sum(size(c) for c in n.get("children", []))

    def cut(n: dict[str, Any], d: int) -> dict[str, Any]:
        out: dict[str, Any] = {"title": _clean(n["title"]) or n["title"], "size": size(n)}
        for k in ("note", "link"):
            if n.get(k):
                out[k] = n[k]
        if n.get("children") and d < depth:
            out["children"] = [cut(c, d + 1) for c in n["children"]]
        return out

    return cut(node, 0)
