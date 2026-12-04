"""Build Atlas's game-dev data files from the upstream projects.

  python core/scripts/build_gamedev_data.py [SRC]

SRC is the folder third_party/install.py fills (default third_party/src). It needs:
  awesome-gamedev-tool/            GameDev-Toolkit/awesome-GameDev-tool (CC0): README.md
  awesome-game-development-tools/  devanasolver/awesome-game-development-tools (CC0): data/entries.json, data/meta.json
  gamedevmind/                     gonglei007/GameDevMind-EN (MIT): xminds/**/*.xmind

Writes core/atlas_core/data/gamedev/tools.json and techmap.json. The upstream projects can sit one folder deeper
(as they do when unpacked from a GitHub zip); the script looks for the files it needs.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "core" / "atlas_core" / "data" / "gamedev"

ENTRY_RE = re.compile(r"^- \*\*\[(?P<name>[^\]]+)\]\((?P<url>[^)\s]+)\)\*\*\s*[–—-]\s*(?P<desc>.*?)\s*(?P<tags>(`[A-Z]+`\s*)*)$")
TAG_RE = re.compile(r"`([A-Z]+)`")
NUM_RE = re.compile(r"^\d+(\.\d+)*\.?\s*")


def find(src: Path, name: str, pattern: str) -> Path:
    base = src / name
    hits = sorted(base.rglob(pattern)) if base.exists() else []
    if not hits:
        sys.exit(f"Could not find {pattern} under {base}. Run third_party/install.py first.")
    return min(hits, key=lambda p: len(p.parts))


def parse_awesome_readme(readme: Path) -> list[dict]:
    tools, section, sub = [], "", ""
    for line in readme.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section, sub = NUM_RE.sub("", line[3:].strip()), ""
            continue
        if line.startswith("### "):
            sub = NUM_RE.sub("", line[4:].strip())
            continue
        m = ENTRY_RE.match(line.strip())
        if not m or not section or section.lower() in ("contents", "legend", "start here", "contributing", "license"):
            continue
        tags = TAG_RE.findall(m.group("tags") or "")
        desc = m.group("desc").strip()
        tools.append({"name": m.group("name").strip(), "url": m.group("url"), "description": desc,
                      "category": section, "subcategory": sub, "tags": tags, "source": "awesome-GameDev-tool"})
    return tools


# The second list's categories, filed under the first list's sections.
SECTION_FOR = {"engine": "Game Engines", "framework": "Frameworks and Libraries", "physics": "Core Libraries, Physics and Math",
               "level": "Level Design and World Building", "art": "2D Art and Pixel Art", "audio": "Audio and Music",
               "net": "Multiplayer, Networking and Backend", "ai": "AI and Procedural Generation",
               "ui": "Core Libraries, Physics and Math"}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


GENERIC = {"engine", "core", "sdk", "runtime", "runtimes", "src", "main", "app", "game", "framework", "lib"}


def _same_project(repo: str, tools: list[dict]) -> dict | None:
    """The first list links websites, the second GitHub repos: match 'godotengine/godot' to Godot Engine.
    Exact names first, then the owner's website for generic repo names ('playcanvas/engine'), then a long
    enough part of the name."""
    owner, name = repo.split("/", 1)
    full = _norm(name)
    short = _norm(re.sub(r"-(engine|runtimes?)$", "", name))
    own = _norm(owner)
    keyed = [(t, _norm(t["name"]), _norm(urlparse(t["url"]).netloc)) for t in tools]
    for t, tn, _ in keyed:
        if tn in (full, short):
            return t
    if name.lower() in GENERIC:
        return next((t for t, _, host in keyed if len(own) >= 4 and host.startswith(own)), None)
    for t, tn, host in keyed:
        if len(short) >= 5 and short in tn:
            return t
    for t, tn, host in keyed:
        if len(own) >= 4 and len(short) >= 4 and host.startswith(own) and short in tn + host:
            return t
    return None


def merge_repo_list(tools: list[dict], entries: Path, meta: Path) -> list[dict]:
    cats = {c["id"]: c["title"] for c in json.loads(meta.read_text(encoding="utf-8")).get("categories", [])}
    by_url = {t["url"].rstrip("/").lower(): t for t in tools}
    added = 0
    for e in json.loads(entries.read_text(encoding="utf-8")):
        url = f"https://github.com/{e['repo']}"
        extra = {"repo": e["repo"], "license": e.get("license"), "last_commit": e.get("last_commit"), "verified": e.get("verified")}
        hit = by_url.get(url.lower()) or _same_project(e["repo"], tools)
        if hit is not None:
            hit.update({k: v for k, v in extra.items() if v})
            if "awesome-game-development-tools" not in hit["source"]:
                hit["source"] += ", awesome-game-development-tools"
            continue
        tags = ["OSS"] if e.get("license") and e["license"] != "NOASSERTION" else []
        tools.append({"name": e["repo"].split("/")[-1], "url": url, "description": e.get("description", ""),
                      "category": SECTION_FOR.get(e.get("category"), cats.get(e.get("category"), "Other")), "subcategory": "",
                      "tags": tags, "source": "awesome-game-development-tools", **extra})
        added += 1
    print(f"awesome-game-development-tools: {added} new, {len(json.loads(entries.read_text()))-added} merged")
    return tools


def _kids(topic: dict) -> list[dict]:
    ch = topic.get("children") or {}
    return list(ch.get("attached") or []) + list(ch.get("detached") or [])


def _clean(title: str) -> str:
    t = re.sub(r"[《》]", "", str(title or "")).strip()
    return re.sub(r"\s+", " ", t)


def _node(topic: dict) -> dict:
    node: dict = {"title": _clean(topic.get("title", ""))}
    if topic.get("href", "").startswith("http"):
        node["link"] = topic["href"]
    note = ((topic.get("notes") or {}).get("plain") or {}).get("content")
    if note:
        node["note"] = " ".join(str(note).split())[:500]
    kids = [_node(k) for k in _kids(topic)]
    kids = [k for k in kids if k["title"] or k.get("children")]
    if kids:
        node["children"] = kids
    return node


def _number(title: str) -> str:
    m = re.match(r"^(x-)?\d+(\.\d+)*", title)
    return m.group(0) if m else ""


def build_techmap(src: Path) -> dict:
    base = find(src, "gamedevmind", "0.Overview.xmind").parent
    maps = {}
    for f in sorted(base.rglob("*.xmind")):
        if f.name == "0.Overview-v2.xmind" or f.stem.startswith("x-"):
            continue  # a picture-only overview and two older draft maps that repeat the numbered ones
        with zipfile.ZipFile(f) as z:
            sheets = json.loads(z.read("content.json"))
        maps[f.stem] = _node(sheets[0]["rootTopic"])
    root = maps.pop("0.Overview")
    root["title"] = "Game development"
    # The overview also holds loose title and link boxes; keep the six numbered capability areas.
    root["children"] = [c for c in root.get("children", []) if re.match(r"^\d", c["title"])]
    # Attach each detailed map under the overview node with the same number (e.g. 2.2.1 under 2.2).
    index: dict[str, dict] = {}

    def walk(n: dict) -> None:
        num = _number(n["title"])
        if num:
            index.setdefault(num, n)
        for c in n.get("children", []):
            walk(c)

    walk(root)
    for stem, tree in sorted(maps.items(), key=lambda kv: kv[0]):
        num = _number(stem) or _number(tree["title"])
        target = index.get(num)
        if target is None:  # a map with no place in the overview: hang it on the root
            root.setdefault("children", []).append(tree)
            continue
        have = {c["title"] for c in target.get("children", [])}
        for c in tree.get("children", []):
            if c["title"] not in have:
                target.setdefault("children", []).append(c)
            else:  # same topic in both: keep the deeper version
                existing = next(x for x in target["children"] if x["title"] == c["title"])
                if len(json.dumps(c)) > len(json.dumps(existing)):
                    target["children"][target["children"].index(existing)] = c
    count = 0

    def tally(n: dict) -> None:
        nonlocal count
        count += 1
        for c in n.get("children", []):
            tally(c)

    tally(root)
    print(f"GameDevMind: {count} topics from {len(maps) + 1} maps")
    return {"source": "https://github.com/gonglei007/GameDevMind-EN", "license": "MIT, Copyright (c) 2022 Gong Lei",
            "topics": count, "root": root}


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "third_party" / "src"
    readme = find(src, "awesome-gamedev-tool", "README.md")
    tools = parse_awesome_readme(readme)
    print(f"awesome-GameDev-tool: {len(tools)} tools")
    tools = merge_repo_list(tools, find(src, "awesome-game-development-tools", "entries.json"),
                            find(src, "awesome-game-development-tools", "meta.json"))
    seen, unique = set(), []
    for t in tools:
        key = (t["name"].lower(), t["url"].rstrip("/").lower())
        if key not in seen:
            seen.add(key)
            unique.append(t)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "tools.json").write_text(json.dumps({
        "sources": [
            {"name": "awesome-GameDev-tool", "url": "https://github.com/GameDev-Toolkit/awesome-GameDev-tool", "license": "CC0-1.0"},
            {"name": "awesome-game-development-tools", "url": "https://github.com/devanasolver/awesome-game-development-tools", "license": "CC0-1.0"},
        ],
        "tags": {"OSS": "open source", "FREE": "free to use", "FREEMIUM": "free tier, paid upgrades", "PAID": "paid",
                 "WEB": "runs in the browser", "AI": "uses generative AI"},
        "tools": unique}, ensure_ascii=False, indent=0), encoding="utf-8")
    (OUT / "techmap.json").write_text(json.dumps(build_techmap(src), ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"Wrote {len(unique)} tools to {OUT / 'tools.json'} and the map to {OUT / 'techmap.json'}")


if __name__ == "__main__":
    main()
