"""Reports: turn a finished task into HUD "blocks" (stats, charts, notes, sources) the app can present.

The blocks are built by the model from the task's own result and the tool output it gathered, so every
number shown traces back to something Atlas actually found. Sources are the web addresses the task
visited, collected from its steps (not invented by the model)."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from .providers.base import Message

REPORTER_PROMPT = """You are REPORTER. Turn the research below into 6 to 14 presentation blocks for a heads-up display.
Use ONLY facts found in the material. Never invent numbers. If the material has few numbers, use notes.
Reply with one JSON object: {"title": "short title", "summary": "two sentences", "blocks": [ ... ]}
Each block is one of:
 {"kind": "stat", "title": "...", "value": "100+", "caption": "what it means"}
 {"kind": "chart", "title": "...", "items": [{"label": "...", "value": 12.5}], "unit": "%", "caption": "..."}
 {"kind": "note", "title": "...", "text": "2-4 sentences"}
 {"kind": "list", "title": "...", "items": ["...", "..."]}
 {"kind": "quote", "text": "...", "source": "who or where"}
Chart values must be plain numbers taken from the material. Put the most important block first.
The material starts with numbered sources [S1], [S2], ... Add "cites": [1, 2] to every block, naming the sources its facts
came from. A stat or chart whose numbers come from no source gets "cites": [] and will be shown as unsourced."""

URL = re.compile(r"https?://[^\s\"'<>)\]\\]+")  # stops at a backslash too: steps are JSON, where a newline is \\n
KINDS = {"stat", "chart", "note", "list", "quote"}


def _clean_block(b: Any) -> dict[str, Any] | None:
    if not isinstance(b, dict) or b.get("kind") not in KINDS:
        return None
    out: dict[str, Any] = {"kind": b["kind"]}
    for k in ("title", "value", "caption", "text", "source", "unit"):
        if isinstance(b.get(k), (str, int, float)) and str(b[k]).strip():
            out[k] = str(b[k]).strip()[:600]
    if b["kind"] == "chart":
        items = []
        for it in b.get("items") or []:
            try:
                items.append({"label": str(it["label"])[:40], "value": float(it["value"])})
            except (KeyError, TypeError, ValueError):
                continue
        if len(items) < 2:
            return None
        out["items"] = items[:8]
    if b["kind"] == "list":
        items = [str(x)[:200] for x in (b.get("items") or []) if str(x).strip()]
        if not items:
            return None
        out["items"] = items[:8]
    if b["kind"] in ("stat",) and "value" not in out:
        return None
    if b["kind"] in ("note", "quote") and "text" not in out:
        return None
    cites = b.get("cites")
    if isinstance(cites, list):
        out["cites"] = sorted({int(c) for c in cites if isinstance(c, (int, float)) or (isinstance(c, str) and c.isdigit())})[:6]
    if b["kind"] in ("stat", "chart") and not out.get("cites"):
        out["unsourced"] = True
    return out


READ_HEAD = re.compile(r"^(?:Web page|YouTube video): (?P<title>.+?)(?: by .+)?$|^Tab \d+: '(?P<tab>.+)' \((?P<url>https?://[^)]+)\)", re.M)


def source_cards(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Numbered sources with title and site. `read` is True only for pages Atlas actually opened and read;
    addresses that only appeared in search results are listed as seen, not read."""
    cards: dict[str, dict[str, Any]] = {}
    for u in sources_of(steps):
        cards[u] = {"url": u, "site": re.sub(r"^www\.", "", u.split("/")[2]) if u.count("/") >= 2 else u, "title": "", "read": False}
    for st in steps:
        p = st.get("payload") or {}
        if st.get("kind") != "tool" or not p.get("ok"):
            continue
        args, out = p.get("arguments") or {}, str(p.get("output") or "")
        m = READ_HEAD.search(out[:400])
        url = (m.group("url") if m and m.group("url") else None) or args.get("url")
        if m and url and url in cards:
            cards[url]["title"] = (m.group("title") or m.group("tab") or "")[:140]
            cards[url]["read"] = True
    out = []
    for i, c in enumerate(cards.values(), 1):
        out.append({"n": i, **c})
    return out


def sources_of(steps: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for s in steps:
        blob = json.dumps(s.get("payload") or {}) + " " + (s.get("summary") or "")
        for u in URL.findall(blob):
            u = u.rstrip(".,;\\")
            if u not in seen and "127.0.0.1" not in u and "localhost" not in u:
                seen.append(u)
    return seen[:60]


def material(run: dict[str, Any], steps: list[dict[str, Any]], limit: int = 24000) -> str:
    cards = source_cards(steps)
    listing = "\n".join(f"[S{c['n']}] {c['url']}" + (f" ({c['title']})" if c["title"] else "") + ("" if c["read"] else " (seen in search results only)")
                         for c in cards)
    parts = [f"Sources:\n{listing or '(none)'}", f"Task: {run.get('objective', '')}", f"Final answer:\n{run.get('result') or ''}"]
    for s in steps:
        if s.get("kind") in ("tool_result", "observation", "tool"):
            parts.append(f"[{s.get('summary', '')}]\n{json.dumps(s.get('payload') or {})[:3000]}")
    text = "\n\n".join(parts)
    return text[:limit]


class Reports:
    def __init__(self, data_dir: Path):
        self.dir = data_dir / "reports"

    def get(self, run_id: str) -> dict[str, Any] | None:
        p = self.dir / f"{re.sub(r'[^A-Za-z0-9_-]', '', run_id)}.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    async def build(self, router: Any, run: dict[str, Any], steps: list[dict[str, Any]]) -> dict[str, Any]:
        msgs = [Message("system", REPORTER_PROMPT), Message("user", material(run, steps))]
        resp = await router.complete("reasoning", msgs, purpose="report", temperature=0.2, json_mode=True)
        raw = resp.content.strip()
        m = re.search(r"\{.*\}", raw, re.S)
        try:
            data = json.loads(m.group(0) if m else raw)
        except ValueError as exc:
            raise ValueError("The model did not send back a usable report. Try again.") from exc
        cards = source_cards(steps)
        blocks = [b for b in (_clean_block(x) for x in data.get("blocks") or []) if b][:16]
        for b in blocks:  # a citation must point at a real source
            if "cites" in b:
                b["cites"] = [c for c in b["cites"] if 1 <= c <= len(cards)]
                if b["kind"] in ("stat", "chart") and not b["cites"]:
                    b["unsourced"] = True
        if not blocks:
            raise ValueError("The model did not find anything to present for this task.")
        report = {
            "run_id": run["id"],
            "title": str(data.get("title") or run.get("objective") or "Report")[:80],
            "summary": str(data.get("summary") or "")[:500],
            "blocks": blocks,
            "sources": [c["url"] for c in cards],
            "source_cards": cards,
            "model": resp.model,
            "created_at": time.time(),
        }
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / f"{re.sub(r'[^A-Za-z0-9_-]', '', run['id'])}.json").write_text(json.dumps(report), encoding="utf-8")
        return report
