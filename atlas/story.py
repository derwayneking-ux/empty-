"""A story bible for the user's own fictional worlds, with a continuity checker.

Characters, places and things, each with facts (eyes: green, born: 1990, home: Port of Spain); events on a timeline
(births, deaths, anything else) with who was there. The continuity check is plain rules, not the AI, so it is the
same every time:

- a fact written down twice with different values (green eyes in chapter 1, blue in chapter 9);
- someone at an event after their death, or before their birth;
- an age that does not match the birth year;
- a new chapter that gives someone a different colour of eyes, hair or skin than the bible, or that brings back
  someone who is dead by the year the chapter is set in.

Everything stays in Atlas's data folder (story.json), one bible per world.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

KINDS = ("character", "place", "thing", "group")
COLOURS = {"black", "blue", "brown", "green", "grey", "gray", "hazel", "amber", "red", "auburn", "blonde", "blond",
           "golden", "silver", "white", "violet", "purple", "pink", "orange", "yellow", "dark", "light", "pale",
           "copper", "chestnut", "honey", "ebony", "olive", "tan", "freckled"}
LOOKS = ("eyes", "hair", "skin", "eye", "beard")


def _key(text: str) -> str:
    return " ".join(str(text).lower().split())


def _year(v: Any) -> int | None:
    m = re.search(r"-?\d{1,5}", str(v))
    return int(m.group()) if m else None


class Bible:
    def __init__(self, path: Path):
        self.path = path

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, data: dict[str, Any]) -> None:
        from .config import write_private

        write_private(self.path, json.dumps(data, indent=1, ensure_ascii=False))

    def world(self, name: str = "") -> dict[str, Any]:
        return self._load().get(_key(name) or "main", {"entries": [], "events": []})

    def worlds(self) -> list[str]:
        return sorted(self._load())

    def _edit(self, world: str, fn) -> Any:
        data = self._load()
        w = data.setdefault(_key(world) or "main", {"entries": [], "events": []})
        out = fn(w)
        self._save(data)
        return out

    def find(self, world: str, name: str) -> dict[str, Any] | None:
        k = _key(name)
        return next((e for e in self.world(world)["entries"]
                     if _key(e["name"]) == k or k in (_key(a) for a in e.get("aliases", []))), None)

    def add(self, world: str, name: str, kind: str = "character", facts: dict[str, Any] | None = None,
            note: str = "", chapter: str = "", aliases: list[str] | None = None) -> dict[str, Any]:
        name = " ".join(str(name).split())[:120]
        if not name:
            raise ToolError("Which character, place or thing?")
        kind = _key(kind) or "character"
        if kind not in KINDS:
            kind = "thing"
        facts = facts if isinstance(facts, dict) else {}

        def go(w):
            k = _key(name)
            e = next((x for x in w["entries"] if _key(x["name"]) == k), None)
            if e is None:
                e = {"id": uuid.uuid4().hex[:8], "name": name, "kind": kind, "facts": [], "notes": [], "aliases": []}
                w["entries"].append(e)
            for fk, fv in facts.items():
                fk, fv = _key(fk)[:40], " ".join(str(fv).split())[:200]
                if fk and fv:
                    e["facts"].append({"key": fk, "value": fv, "chapter": str(chapter)[:60], "at": time.time()})
            if note.strip():
                e["notes"].append({"text": note.strip()[:1000], "chapter": str(chapter)[:60]})
            for a in aliases or []:
                if _key(a) and _key(a) not in map(_key, e["aliases"]):
                    e["aliases"].append(" ".join(str(a).split())[:80])
            return e

        return self._edit(world, go)

    def event(self, world: str, title: str, year: Any = None, who: list[str] | None = None, place: str = "",
              kind: str = "", chapter: str = "") -> dict[str, Any]:
        title = " ".join(str(title).split())[:200]
        if not title:
            raise ToolError("What happens in this event?")
        kind = _key(kind)
        if kind not in ("birth", "death"):
            low = title.lower()
            kind = "death" if re.search(r"\b(dies|died|killed|death|murdered|slain)\b", low) else (
                "birth" if re.search(r"\b(born|birth)\b", low) else "event")
        item = {"id": uuid.uuid4().hex[:8], "title": title, "year": _year(year) if year not in (None, "") else None,
                "who": [" ".join(str(x).split()) for x in (who or []) if str(x).strip()][:30],
                "place": " ".join(str(place).split())[:120], "kind": kind, "chapter": str(chapter)[:60]}
        def go(w):
            w["events"].append(item)
            known = {_key(n) for e in w["entries"] for n in [e["name"], *e.get("aliases", [])]}
            for n in item["who"]:  # people named in an event join the bible
                if _key(n) not in known:
                    w["entries"].append({"id": uuid.uuid4().hex[:8], "name": n, "kind": "character", "facts": [],
                                         "notes": [], "aliases": []})
                    known.add(_key(n))
            return item

        return self._edit(world, go)

    def facts_of(self, e: dict[str, Any]) -> dict[str, str]:
        """The latest value of each fact."""
        out: dict[str, str] = {}
        for f in e["facts"]:
            out[f["key"]] = f["value"]
        return out


def _life_years(w: dict[str, Any], e: dict[str, Any], bible: Bible) -> tuple[int | None, int | None]:
    facts = bible.facts_of(e)
    born, died = _year(facts.get("born", "")) if "born" in facts else None, _year(facts.get("died", "")) if "died" in facts else None
    names = {_key(e["name"]), *map(_key, e.get("aliases", []))}
    for ev in w["events"]:
        if ev["year"] is None or not names & set(map(_key, ev["who"])):
            continue
        if ev["kind"] == "birth" and born is None:
            born = ev["year"]
        if ev["kind"] == "death" and died is None:
            died = ev["year"]
    return born, died


def continuity(bible: Bible, world: str = "", text: str = "", year: Any = None) -> list[str]:
    """Problems in the bible itself and, when given, in a new chapter against it."""
    w = bible.world(world)
    issues: list[str] = []
    for e in w["entries"]:
        seen: dict[str, dict[str, Any]] = {}
        for f in e["facts"]:
            before = seen.get(f["key"])
            if before and _key(before["value"]) != _key(f["value"]) and f["key"] not in ("age", "note", "status"):
                where = lambda x: f" ({x['chapter']})" if x["chapter"] else ""  # noqa: E731
                issues.append(f"{e['name']}: {f['key']} is \"{before['value']}\"{where(before)} but later "
                              f"\"{f['value']}\"{where(f)}.")
            seen[f["key"]] = f
        born, died = _life_years(w, e, bible)
        if born is not None and died is not None and died < born:
            issues.append(f"{e['name']} dies in {died}, before being born in {born}.")
        names = {_key(e["name"]), *map(_key, e.get("aliases", []))}
        for ev in w["events"]:
            if ev["year"] is None or ev["kind"] in ("birth", "death") or not names & set(map(_key, ev["who"])):
                continue
            if died is not None and ev["year"] > died:
                issues.append(f"{e['name']} is at \"{ev['title']}\" in {ev['year']}, after dying in {died}.")
            if born is not None and ev["year"] < born:
                issues.append(f"{e['name']} is at \"{ev['title']}\" in {ev['year']}, before being born in {born}.")
        for f in e["facts"]:
            if f["key"] == "age" and born is not None:
                m = re.search(r"(\d+)\D+(-?\d{3,5})", f["value"])  # "12 in 2004"
                if m and int(m.group(2)) - born != int(m.group(1)):
                    issues.append(f"{e['name']} is {m.group(1)} in {m.group(2)}, but born in {born} that makes "
                                  f"{int(m.group(2)) - born}.")
    if text.strip():
        issues += _check_text(bible, w, text, _year(year) if year not in (None, "") else None)
    return list(dict.fromkeys(issues))


def _check_text(bible: Bible, w: dict[str, Any], text: str, year: int | None) -> list[str]:
    issues = []
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    for e in w["entries"]:
        names = [e["name"], *e.get("aliases", [])]
        first = {n.split()[0] for n in names if n.split()}
        pat = re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(set(names) | first, key=len, reverse=True)) + r")\b",
                         re.I)
        facts = bible.facts_of(e)
        said = [s for s in sentences if pat.search(s)]
        if not said:
            continue
        for look in LOOKS:
            want = facts.get(look) or facts.get(look + "s") or facts.get(look.rstrip("s"))
            if not want:
                continue
            want_words = set(re.findall(r"[a-z]+", want.lower()))
            for s in said:
                for m in re.finditer(r"\b((?:[a-z]+[- ]+){1,2})" + look + r"\b", s.lower()):
                    said_colours = [x for x in re.findall(r"[a-z]+", m.group(1)) if x in COLOURS]
                    word = said_colours[-1] if said_colours else ""
                    if word and word not in want_words and not (word in ("gray", "grey") and
                                                               want_words & {"gray", "grey"}):
                        near, at = _nearest(w, s[:m.start() + 1])
                        if near is not e or re.search(r"\b(" + "|".join(LOOKS) + r")\b", s.lower()[at:m.start()]):
                            continue  # someone else is named closer, or this name's looks were already described
                        issues.append(f"In the new text, {e['name']} has {word} {look}, but the bible says {want}: "
                                      f"\"{s.strip()[:140]}\"")
        _, died = _life_years(w, e, bible)
        if year is not None and died is not None and year > died:
            issues.append(f"{e['name']} appears in a chapter set in {year}, but died in {died} "
                          f"(fine for a memory or a flashback).")
    return issues


def _nearest(w: dict[str, Any], before: str) -> tuple[dict[str, Any] | None, int]:
    """The entry named last in this piece of text (by full name, alias, or first name)."""
    best, at = None, -1
    for o in w["entries"]:
        names = {o["name"], *o.get("aliases", [])}
        names |= {n.split()[0] for n in names if n.split()}
        for n in names:
            for m in re.finditer(r"\b" + re.escape(n) + r"\b", before, re.I):
                if m.start() > at:
                    best, at = o, m.start()
    return best, max(at, 0)


def bible_text(bible: Bible, world: str = "", name: str = "") -> str:
    w = bible.world(world)
    if name:
        e = bible.find(world, name)
        if e is None:
            raise ToolError(f"There is no {name} in the story bible yet.")
        entries = [e]
    else:
        entries = sorted(w["entries"], key=lambda x: (KINDS.index(x["kind"]) if x["kind"] in KINDS else 9, x["name"]))
    if not entries:
        return "The story bible is empty. Tell Atlas about a character, place or event to start it."
    lines = []
    for e in entries:
        alias = f" (also {', '.join(e['aliases'])})" if e.get("aliases") else ""
        lines.append(f"## {e['name']}{alias} [{e['kind']}]")
        for k, v in bible.facts_of(e).items():
            lines.append(f"- {k}: {v}")
        for n in e["notes"][-5:]:
            lines.append(f"- note{' (' + n['chapter'] + ')' if n['chapter'] else ''}: {n['text']}")
        names = {_key(e["name"]), *map(_key, e.get("aliases", []))}
        mine = [ev for ev in w["events"] if names & set(map(_key, ev["who"]))]
        if mine:
            lines.append("- in: " + "; ".join(f"{ev['title']}{' (' + str(ev['year']) + ')' if ev['year'] is not None else ''}"
                                             for ev in mine))
    return "\n".join(lines)


def timeline_text(bible: Bible, world: str = "") -> str:
    events = bible.world(world)["events"]
    if not events:
        return "No events on the timeline yet."
    dated = sorted((e for e in events if e["year"] is not None), key=lambda e: e["year"])
    undated = [e for e in events if e["year"] is None]
    lines = [f"- {e['year']}: {e['title']}" + (f" ({', '.join(e['who'])})" if e["who"] else "")
             + (f", {e['place']}" if e["place"] else "") for e in dated]
    lines += [f"- (no year): {e['title']}" for e in undated]
    return "Timeline:\n" + "\n".join(lines)


def build_story_tools(bible: Bible) -> dict[str, Tool]:
    s = {"type": "string"}
    world = {"type": "string", "description": "Which story world (leave out for the main one)."}

    async def add(a):
        facts = a.get("facts") or {}
        if isinstance(facts, str):
            facts = dict(p.split(":", 1) for p in re.split(r"[;\n]", facts) if ":" in p)
        e = bible.add(a.get("world", ""), a.get("name", ""), a.get("kind", "character"), facts, a.get("note", ""),
                      a.get("chapter", ""), a.get("aliases") if isinstance(a.get("aliases"), list) else None)
        problems = [i for i in continuity(bible, a.get("world", "")) if i.startswith(e["name"])]
        return ToolResult(True, f"In the story bible: {e['name']} ({e['kind']}), {len(bible.facts_of(e))} facts."
                          + ("\nContinuity: " + " ".join(problems) if problems else ""))

    async def event(a):
        who = a.get("who") or []
        if isinstance(who, str):
            who = [x.strip() for x in re.split(r",| and ", who) if x.strip()]
        ev = bible.event(a.get("world", ""), a.get("title", ""), a.get("year"), who, a.get("place", ""),
                         a.get("kind", ""), a.get("chapter", ""))
        problems = [i for i in continuity(bible, a.get("world", "")) if any(i.startswith(n) for n in ev["who"])]
        return ToolResult(True, f"On the timeline: {ev['title']}" + (f" ({ev['year']})" if ev["year"] is not None else "")
                          + "." + ("\nContinuity: " + " ".join(problems) if problems else ""))

    async def show(a):
        return ToolResult(True, bible_text(bible, a.get("world", ""), a.get("name", "")))

    async def timeline(a):
        return ToolResult(True, timeline_text(bible, a.get("world", "")))

    async def check(a):
        issues = continuity(bible, a.get("world", ""), a.get("text", ""), a.get("year"))
        if not issues:
            return ToolResult(True, "No continuity problems found (checked: facts, births and deaths, ages"
                              + (", and the new text against the bible" if a.get("text") else "") + ").")
        return ToolResult(True, f"{len(issues)} continuity problem(s):\n" + "\n".join(f"- {i}" for i in issues))

    return {
        "story_add": Tool("story_add", "Add or update a character, place, thing or group in the user's story bible, with "
                          "facts (e.g. {\"eyes\": \"green\", \"born\": \"1990\"}), a note and the chapter it comes from.",
                          _obj({"name": s, "kind": {"type": "string", "enum": list(KINDS)},
                                "facts": {"type": "object"}, "note": s, "chapter": s,
                                "aliases": {"type": "array", "items": s}, "world": world}, ["name"]),
                          lambda a: Risk.PERSONAL, add),
        "story_event": Tool("story_event", "Put an event of the user's story on its timeline: what happens, the year, "
                            "who is there, where (births and deaths are noticed from the words).",
                            _obj({"title": s, "year": {"type": "integer"}, "who": {"type": "array", "items": s},
                                  "place": s, "kind": {"type": "string", "enum": ["birth", "death", "event"]},
                                  "chapter": s, "world": world}, ["title"]),
                            lambda a: Risk.PERSONAL, event),
        "story_show": Tool("story_show", "Show the story bible, or one entry of it.", _obj({"name": s, "world": world}, []),
                           lambda a: Risk.READ, show),
        "story_timeline": Tool("story_timeline", "The story's timeline, in order.", _obj({"world": world}, []),
                               lambda a: Risk.READ, timeline),
        "story_check": Tool("story_check", "Check the story for continuity mistakes; give a new chapter's text (and the "
                            "year it is set in) to check it against the bible.",
                            _obj({"text": s, "year": {"type": "integer"}, "world": world}, []),
                            lambda a: Risk.READ, check),
    }
