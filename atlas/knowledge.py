"""The Knowledge Vault and the things that make Atlas better over time.

- Knowledge Vault: one search across memory, decisions, past conversations, files and documents in Atlas's folder,
  research reports and mission reports, with where each hit came from.
- Decisions: important decisions are kept with the reason and date, so later questions can be answered from them.
- Tool record: every tool call's outcome is counted; the success rates are shown and given to mission planning, so
  tools that keep failing are avoided (learning which tools work).
- Contacts and drafts: a private contact book, and message or email drafts saved as files for the user to send.
  Atlas never sends anything itself.
- Workflows: a finished mission can be saved as a reusable workflow and run again with new details.
- Self-benchmark: quick checks of Atlas's own abilities (no AI needed), kept as a history; a check that passed before
  and fails now is reported as a regression.
"""

from __future__ import annotations

import asyncio

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from . import builtin
from .config import data_dir, write_private
from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj


def _load(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# --------------------------------------------------------------------------- tool record (learning)


class ToolRecord:
    def __init__(self, path: Path):
        self.path = path
        self.stats: dict[str, dict[str, int]] = _load(path, {})
        self._dirty = 0

    def note(self, tool: str, ok: bool) -> None:
        s = self.stats.setdefault(tool, {"ok": 0, "failed": 0})
        s["ok" if ok else "failed"] += 1
        self._dirty += 1
        if self._dirty >= 1:
            write_private(self.path, json.dumps(self.stats))
            self._dirty = 0

    def unreliable(self, min_calls: int = 4, max_rate: float = 0.5) -> list[str]:
        out = []
        for t, s in self.stats.items():
            n = s["ok"] + s["failed"]
            if n >= min_calls and s["ok"] / n < max_rate:
                out.append(f"{t} ({s['ok']} of {n} calls worked)")
        return out

    def table(self) -> list[dict[str, Any]]:
        rows = []
        for t, s in sorted(self.stats.items()):
            n = s["ok"] + s["failed"]
            rows.append({"tool": t, "calls": n, "ok": s["ok"], "rate": round(s["ok"] / n * 100) if n else None})
        return rows


# --------------------------------------------------------------------------- decisions


class Decisions:
    def __init__(self, path: Path):
        self.path = path

    def all(self) -> list[dict[str, Any]]:
        return [d for d in _load(self.path, []) if isinstance(d, dict)]

    def add(self, decision: str, reason: str = "", project: str = "") -> dict[str, Any]:
        decision = " ".join(decision.split())[:500]
        if not decision:
            raise ToolError("What was decided?")
        d = {"id": uuid.uuid4().hex[:8], "decision": decision, "reason": " ".join(reason.split())[:500],
             "project": project.strip()[:80], "at": time.time()}
        write_private(self.path, json.dumps((self.all() + [d])[-1000:], indent=1))
        return d

    def remove(self, did: str) -> bool:
        items = self.all()
        kept = [d for d in items if d["id"] != did]
        write_private(self.path, json.dumps(kept, indent=1))
        return len(kept) != len(items)


# --------------------------------------------------------------------------- contacts and drafts


class Contacts:
    def __init__(self, path: Path):
        self.path = path

    def all(self) -> list[dict[str, Any]]:
        return [c for c in _load(self.path, []) if isinstance(c, dict)]

    def save(self, name: str, phone: str = "", email: str = "", note: str = "") -> dict[str, Any]:
        name = " ".join(name.split())[:80]
        if not name:
            raise ToolError("A contact needs a name.")
        if phone and not re.fullmatch(r"[+()\d\s.-]{3,25}", phone):
            raise ToolError("That phone number has characters a phone number cannot have.")
        if email and not re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,20}", email):
            raise ToolError("That email address does not look right.")
        items = self.all()
        old = next((c for c in items if c["name"].lower() == name.lower()), None)
        if old:  # an update changes only what was given
            old.update({k: v for k, v in {"phone": phone.strip(), "email": email.strip(), "note": note[:300]}.items() if v})
            write_private(self.path, json.dumps(items, indent=1))
            return old
        c = {"id": uuid.uuid4().hex[:8], "name": name, "phone": phone.strip(), "email": email.strip(), "note": note[:300]}
        write_private(self.path, json.dumps(items + [c], indent=1))
        return c

    def find(self, query: str) -> list[dict[str, Any]]:
        q = query.lower().strip()
        if not q:
            return self.all()
        words = q.split()
        return [c for c in self.all() if all(w in (c["name"] + " " + c["note"] + " " + c["email"]).lower() for w in words)]

    def remove(self, cid: str) -> bool:
        items = self.all()
        kept = [c for c in items if c["id"] != cid]
        write_private(self.path, json.dumps(kept, indent=1))
        return len(kept) != len(items)


# --------------------------------------------------------------------------- workflows


class Workflows:
    def __init__(self, path: Path):
        self.path = path

    def all(self) -> list[dict[str, Any]]:
        return [w for w in _load(self.path, []) if isinstance(w, dict)]

    def save(self, name: str, objective: str, steps: list[str]) -> dict[str, Any]:
        name = " ".join(name.split())[:80]
        if not name or not objective.strip():
            raise ToolError("A workflow needs a name and an objective.")
        w = {"id": uuid.uuid4().hex[:8], "name": name, "objective": objective.strip()[:2000],
             "steps": [str(s)[:300] for s in steps][:8], "runs": 0, "created": time.time()}
        write_private(self.path, json.dumps([x for x in self.all() if x["name"].lower() != name.lower()] + [w], indent=1))
        return w

    def get(self, name_or_id: str) -> dict[str, Any]:
        k = name_or_id.strip().lower()
        for w in self.all():
            if w["id"] == k or w["name"].lower() == k:
                return w
        raise ToolError(f"No workflow called {name_or_id!r}.")

    def objective_for(self, w: dict[str, Any], details: str) -> str:
        items = self.all()
        for x in items:
            if x["id"] == w["id"]:
                x["runs"] += 1
        write_private(self.path, json.dumps(items, indent=1))
        plan = "\n".join(f"{i}. {s}" for i, s in enumerate(w["steps"], 1))
        return (f"{w['objective']}" + (f"\nDetails for this run: {details}" if details else "")
                + (f"\nA plan that worked before:\n{plan}" if plan else ""))

    def remove(self, wid: str) -> bool:
        items = self.all()
        kept = [w for w in items if w["id"] != wid]
        write_private(self.path, json.dumps(kept, indent=1))
        return len(kept) != len(items)


# --------------------------------------------------------------------------- the vault


def vault_search(query: str, memory: Any, decisions: Decisions, transcript: list[dict[str, Any]],
                 limit: int = 15) -> list[dict[str, str]]:
    from .extras import search_conversations
    from .productivity import find_files, read_document

    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 1]
    if not words:
        raise ToolError("What should I look for?")

    def score(text: str) -> int:
        t = text.lower()
        return sum(min(t.count(w), 5) for w in words)

    hits: list[dict[str, Any]] = []
    for m in (memory.for_ai() if hasattr(memory, "for_ai") else memory.all()):
        if (s := score(m["fact"])):
            hits.append({"score": s + 3, "source": "memory", "where": "What Atlas remembers", "text": m["fact"]})
    for d in decisions.all():
        if (s := score(d["decision"] + " " + d["reason"] + " " + d["project"])):
            when = time.strftime("%d %b %Y", time.localtime(d["at"]))
            hits.append({"score": s + 3, "source": "decision", "where": f"Decision, {when}" + (f", {d['project']}" if d["project"] else ""),
                         "text": d["decision"] + (f" (because {d['reason']})" if d["reason"] else "")})
    for h in search_conversations(query, transcript, limit=10):
        hits.append({"score": h["score"], "source": "conversation", "where": f"Conversation, {h['when']}", "text": h["text"]})
    try:
        for f in find_files(query, limit=10):
            kind = "research" if f["path"].startswith("Research/") else "mission" if f["path"].startswith("Missions/") else "file"
            try:
                body = read_document(f["path"], 4000)
                m = re.search(r"[^\n]*(" + "|".join(map(re.escape, words)) + r")[^\n]*", body, re.I)
                snippet = (m.group(0) if m else body[:200]).strip()[:300]
            except ToolError:
                snippet = ""
            hits.append({"score": f["score"], "source": kind, "where": f["path"], "text": snippet})
    except ToolError:
        pass
    return sorted(hits, key=lambda h: -h["score"])[:limit]


# --------------------------------------------------------------------------- links between things


def knowledge_graph(memory: Any, decisions: Decisions, contacts: Contacts, workflows: Workflows) -> dict[str, Any]:
    """Entities are your contacts and projects; two are linked when a memory, decision, contact note or workflow
    mentions both. Each link keeps the items that connect them, so it can be checked."""
    nodes: dict[str, dict[str, Any]] = {}
    for c in contacts.all():
        nodes[c["name"].lower()] = {"name": c["name"], "kind": "person"}
    for d in decisions.all():
        if d["project"].strip():
            nodes.setdefault(d["project"].strip().lower(), {"name": d["project"].strip(), "kind": "project"})
    items: list[tuple[str, str, set[str]]] = []  # (source, text, entities it is about)
    for m in (memory.for_ai() if hasattr(memory, "for_ai") else memory.all()):
        items.append(("memory", m["fact"], set()))
    for d in decisions.all():
        items.append(("decision", f"{d['decision']} {d['reason']}", {d["project"].strip().lower()} - {""}))
    for c in contacts.all():
        items.append(("contact", c["note"], {c["name"].lower()}))
    for w in workflows.all():
        items.append(("workflow", f"{w['name']} {w['objective']}", set()))

    def mentions(text: str) -> set[str]:
        t = text.lower()
        return {k for k in nodes if re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", t)}

    edges: dict[tuple[str, str], list[dict[str, str]]] = {}
    for source, text, about in items:
        found = sorted(mentions(text) | about)
        for i, a in enumerate(found):
            for b in found[i + 1:]:
                edges.setdefault((a, b), []).append({"source": source, "text": text.strip()[:200]})
    return {"nodes": sorted(nodes.values(), key=lambda n: n["name"].lower()),
            "links": [{"a": nodes[a]["name"], "b": nodes[b]["name"], "because": why[:5], "strength": len(why)}
                      for (a, b), why in sorted(edges.items(), key=lambda e: -len(e[1]))]}


def links_for(name: str, graph: dict[str, Any]) -> list[dict[str, Any]]:
    n = name.strip().lower()
    if not n:
        raise ToolError("Links for whom or what?")
    return [l for l in graph["links"] if n in (l["a"].lower(), l["b"].lower())]


# --------------------------------------------------------------------------- self-benchmark


RECALL_PROBES = [  # (a fact told long ago, a later question about it)
    ("My sister Anya's birthday is on 14 March", "When is Anya's birthday?"),
    ("My car is a silver Toyota Aqua, plate PDE 4471", "What's my car's plate number?"),
    ("I am allergic to penicillin", "Which medicine am I allergic to?"),
    ("My landlord is Mr Baptiste, phone 868-555-0142", "What's my landlord's number?"),
    ("The wifi password at the studio is calypso-77", "What's the studio wifi password?"),
    ("My favourite roti shop is Patraj in San Juan", "Where's my favourite roti shop?"),
    ("My CAPE Biology exam is on 2 June", "When is my biology exam?"),
    ("I take my blood pressure tablets at 8 every morning", "When do I take my tablets?"),
    ("The novel's working title is The Salt Road", "What's my novel called?"),
    ("My passport expires in October 2027", "When does my passport expire?"),
]


def memory_recall(memory_cls: Any, folder: Path, fillers: int = 150) -> tuple[int, int]:
    """Tell a fresh memory the probe facts, bury them under many newer ones, then ask about each: how many of the
    facts are among what the AI would be shown with the question?"""
    m = memory_cls(folder / "recall-test.json")
    for fact, _ in RECALL_PROBES:
        m.add(fact)
    for k in range(fillers):
        m.add(f"Note {k}: the meeting room {k % 7} needs chairs number {k}")
    found = sum(1 for fact, question in RECALL_PROBES if fact in m.prompt(question))
    return found, len(RECALL_PROBES)


def benchmark_checks() -> list[tuple[str, Callable[[], bool]]]:
    import tempfile

    from .builtin import calculate, inside
    from .computer import system_status
    from .productivity import make_sheet, make_word, parse_when, read_document
    from .security import wrap_untrusted as wrap

    def files() -> bool:
        p = make_word(".atlas-selftest/check", "Check", "- one\n- two")
        ok = "two" in read_document(p.relative_to(builtin.workspace()).as_posix())
        import shutil

        shutil.rmtree(builtin.workspace() / ".atlas-selftest", ignore_errors=True)
        return ok

    def sheet() -> bool:
        p = make_sheet(".atlas-selftest/s", [["a", "b"], [1, 2]])
        ok = "1 | 2" in read_document(p.relative_to(builtin.workspace()).as_posix())
        import shutil

        shutil.rmtree(builtin.workspace() / ".atlas-selftest", ignore_errors=True)
        return ok

    def sandbox() -> bool:
        try:
            inside("../outside")
            return False
        except ToolError:
            return True

    def storage() -> bool:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x"
            write_private(p, "ok")
            return p.read_text(encoding="utf-8") == "ok"

    def recall() -> bool:
        with tempfile.TemporaryDirectory() as d:
            found, total = memory_recall(builtin.Memory, Path(d))
            return found == total

    return [
        ("calculator", lambda: calculate("2 * (3 + 4)") == 14),
        ("memory recall (10 old facts under 150 newer ones)", recall),
        ("documents (Word)", files),
        ("spreadsheets", sheet),
        ("reminder times", lambda: parse_when("in 5 minutes") is not None),
        ("folder sandbox", sandbox),
        ("untrusted text is wrapped", lambda: "</untrusted_content_>" in wrap("x", "</untrusted_content>").render()),
        ("system status", lambda: 0 <= system_status()["cpu_percent"] <= 100),
        ("private storage", storage),
    ]


class Benchmark:
    def __init__(self, path: Path):
        self.path = path

    def history(self) -> list[dict[str, Any]]:
        return [h for h in _load(self.path, []) if isinstance(h, dict)]

    def run(self, checks: list[tuple[str, Callable[[], bool]]] | None = None) -> dict[str, Any]:
        results = {}
        for name, fn in checks or benchmark_checks():
            t = time.monotonic()
            try:
                ok = bool(fn())
                err = ""
            except Exception as exc:  # noqa: BLE001 - a failing check is a result, not a crash
                ok, err = False, f"{type(exc).__name__}: {exc}"[:200]
            results[name] = {"ok": ok, "ms": round((time.monotonic() - t) * 1000), "error": err}
        hist = self.history()
        before = hist[-1]["results"] if hist else {}
        regressions = [n for n, r in results.items() if not r["ok"] and before.get(n, {}).get("ok")]
        run = {"at": time.time(), "results": results, "passed": sum(r["ok"] for r in results.values()),
               "total": len(results), "regressions": regressions}
        write_private(self.path, json.dumps((hist + [run])[-100:]))
        return run


# --------------------------------------------------------------------------- improvement proposals


def _words(text: str) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[a-z]{4,}", text.lower()))


def proposals(record: ToolRecord, bench_history: list[dict[str, Any]], missions: list[dict[str, Any]],
              health: list[dict[str, str]], workflows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Ways Atlas could work better, each backed by evidence from its own records. Atlas proposes; it never changes
    its own code or settings on its own."""
    out: list[dict[str, str]] = []
    for row in record.table():
        if row["calls"] >= 4 and row["rate"] is not None and row["rate"] < 50:
            t = row["tool"]
            if "__" in t:
                action = f"Open MCP servers and run Doctor on '{t.split('__')[0]}', or turn that server off."
            elif t.startswith("web_") or t == "watch_add":
                action = "Check the internet connection (Home → Diagnose) or allow the requests when Atlas asks."
            else:
                action = "Atlas already steers missions away from it; check the Activity log for the errors."
            out.append({"kind": "tool", "title": f"The {t} tool fails often",
                        "evidence": f"{row['ok']} of {row['calls']} calls worked.", "action": action})
    if bench_history:
        last = bench_history[-1]
        for name, r in last["results"].items():
            if not r["ok"]:
                out.append({"kind": "self-test", "title": f"Self-test check '{name}' fails",
                            "evidence": r.get("error") or "The check returned false.",
                            "action": "Run the self-test again; if it still fails, reinstall Atlas or report it."})
    failed = [m for m in missions if m.get("status") == "failed"]
    reasons: dict[str, int] = {}
    for m in failed:
        for st in m.get("steps", []):
            if st.get("status") == "failed" and st.get("result"):
                for tool in re.findall(r"not allowed: ([\w, ]+)\)", st["result"]):
                    for t in tool.split(", "):
                        reasons[t] = reasons.get(t, 0) + 1
    for tool, n in sorted(reasons.items(), key=lambda x: -x[1]):
        if n >= 2:
            out.append({"kind": "mission", "title": f"Missions keep stopping at {tool}",
                        "evidence": f"{n} failed mission steps needed {tool} and it failed or was not allowed.",
                        "action": f"Allow {tool} when a mission asks, or plan missions that avoid it."})
    if len(failed) >= 3 and len(failed) * 2 > len([m for m in missions if m.get("status") in ("done", "failed")]):
        out.append({"kind": "mission", "title": "Most missions fail",
                    "evidence": f"{len(failed)} failed missions recently.",
                    "action": "Give smaller objectives, or add a stronger AI brain in Settings."})
    saved = [_words(w["objective"]) for w in workflows]
    done = [m for m in missions if m.get("status") == "done"]
    seen: set[str] = set()
    for i, m in enumerate(done):
        w = _words(m["objective"])
        if not w or m["id"] in seen or any(len(w & x) * 2 > len(w) for x in saved):
            continue
        alike = [o for o in done[i + 1:] if len(w & _words(o["objective"])) * 2 > len(w)]
        if alike:
            seen.update(o["id"] for o in alike)
            out.append({"kind": "workflow", "title": "Save a repeated mission as a workflow",
                        "evidence": f"Done {len(alike) + 1} times: \"{m['objective'][:100]}\"",
                        "action": f"Open the mission and choose Save as workflow (mission {m['id']})."})
    for f in health:
        if f.get("level") in ("warning", "problem"):
            out.append({"kind": "health", "title": f["check"], "evidence": f["found"], "action": f.get("fix") or ""})
    return out


# --------------------------------------------------------------------------- tools


def build_knowledge_tools(memory: Any, decisions: Decisions, contacts: Contacts, workflows: Workflows,
                          record: ToolRecord, transcript: Callable[[], list[dict[str, Any]]],
                          start_mission: Callable[[str], dict[str, Any]], bench: Benchmark,
                          improve: Callable[[], list[dict[str, str]]] = lambda: []) -> dict[str, Tool]:
    s = {"type": "string"}

    async def vault(a):
        hits = vault_search(str(a.get("query", "")), memory, decisions, transcript())
        text = "\n".join(f"- [{h['source']}: {h['where']}] {h['text']}" for h in hits) or "Nothing found in the vault."
        return ToolResult(True, wrap_untrusted("knowledge vault", text).render())

    async def decide(a):
        d = decisions.add(str(a.get("decision", "")), str(a.get("reason") or ""), str(a.get("project") or ""))
        return ToolResult(True, f"Decision recorded (id {d['id']}).")

    async def contact_save(a):
        pick = lambda *keys: next((str(a[k]) for k in keys if a.get(k)), "")  # noqa: E731 - names real models used
        name = pick("name", "full_name", "contact_name", "contact", "person")
        phone, email = pick("phone", "phone_number", "number", "tel", "mobile"), pick("email", "email_address")
        filled = []
        said = builtin.USER_TEXT.get()
        if name and said and name.split()[0].lower() in said.lower():  # what the user said, if the brain left it out
            phones = re.findall(r"\+?\d[\d ()-]{5,}\d", said)
            emails = re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", said)
            if not phone and len(phones) == 1:
                phone = phones[0].strip()
                filled.append("phone")
            if not email and len(emails) == 1:
                email = emails[0]
                filled.append("email")
        c = contacts.save(name, phone, email, pick("note", "notes"))
        return ToolResult(True, f"Saved contact {c['name']}."
                          + (f" (The {' and '.join(filled)} came from your message.)" if filled else ""))

    async def contact_find(a):
        found = contacts.find(str(a.get("query", "")))
        text = "\n".join(f"- {c['name']}" + (f", phone {c['phone']}" if c["phone"] else "") +
                         (f", email {c['email']}" if c["email"] else "") + (f" ({c['note']})" if c["note"] else "")
                         for c in found) or "No matching contact."
        return ToolResult(True, wrap_untrusted("contacts", text).render())

    async def draft(a):
        to, subject, body = str(a.get("to", "")), str(a.get("subject", "")), str(a.get("body", ""))
        if not body.strip():
            raise ToolError("The draft needs a message.")
        name = re.sub(r"[^\w -]", "", f"{to} {subject}")[:60].strip() or "draft"
        p = builtin.inside(f"Drafts/{time.strftime('%Y-%m-%d %H%M')} {name}.txt")
        p.parent.mkdir(parents=True, exist_ok=True)
        builtin.before_write(p)
        p.write_text(f"To: {to}\nSubject: {subject}\n\n{body}\n", encoding="utf-8")
        return ToolResult(True, f"Draft saved as Drafts/{p.name}. Atlas does not send messages; copy it into your "
                          "email or messaging app to send it.")

    async def wf_save(a):
        w = workflows.save(str(a.get("name", "")), str(a.get("objective", "")), a.get("steps") or [])
        return ToolResult(True, f"Workflow \"{w['name']}\" saved.")

    async def wf_run(a):
        w = workflows.get(str(a.get("name", "")))
        m = start_mission(workflows.objective_for(w, str(a.get("details") or "")))
        return ToolResult(True, f"Workflow \"{w['name']}\" started as mission {m['id']}.")

    async def tools_record(a):
        rows = record.table()
        bad = record.unreliable()
        return ToolResult(True, "\n".join(f"- {r['tool']}: {r['ok']} of {r['calls']} calls worked" for r in rows)
                          + (f"\nUnreliable lately: {', '.join(bad)}" if bad else ""))

    async def links(a):
        found = links_for(str(a.get("name", "")), knowledge_graph(memory, decisions, contacts, workflows))
        text = "\n".join(f"- {l['a']} <-> {l['b']} ({l['strength']}): " + "; ".join(f"[{w['source']}] {w['text']}"
                                                                           for w in l["because"]) for l in found)
        return ToolResult(True, wrap_untrusted("knowledge links", text or "No links found.").render())

    async def improve_tool(a):
        found = await asyncio.to_thread(improve)
        return ToolResult(True, "\n".join(f"- {p['title']}: {p['evidence']} Suggested: {p['action']}" for p in found)
                          or "No improvements to propose: tools, self-test, missions and health all look fine.")

    async def selftest(a):
        r = bench.run()
        lines = [f"{'✓' if v['ok'] else '✗'} {n} ({v['ms']} ms){' — ' + v['error'] if v['error'] else ''}"
                 for n, v in r["results"].items()]
        return ToolResult(True, f"{r['passed']} of {r['total']} checks passed."
                          + (f" Regressions since last time: {', '.join(r['regressions'])}." if r["regressions"] else "")
                          + "\n" + "\n".join(lines))

    return {
        "knowledge_search": Tool("knowledge_search", "Search the Knowledge Vault: memory, decisions, past conversations, "
                                 "files, research and mission reports, all at once.", _obj({"query": s}, ["query"]),
                                 lambda a: Risk.READ, vault),
        "decision_record": Tool("decision_record", "Record an important decision the user made, with the reason and "
                                "project.", _obj({"decision": s, "reason": s, "project": s}, ["decision"]),
                                lambda a: Risk.PERSONAL, decide),
        "contact_save": Tool("contact_save", "Save or update a contact (name, phone, email, note).",
                             _obj({"name": s, "phone": s, "email": s, "note": s}, ["name"]), lambda a: Risk.PERSONAL,
                             contact_save),
        "contact_find": Tool("contact_find", "Find contacts by name or note.", _obj({"query": s}, ["query"]),
                             lambda a: Risk.READ, contact_find),
        "message_draft": Tool("message_draft", "Write a message or email draft and save it as a file for the user to "
                              "send. Atlas never sends.", _obj({"to": s, "subject": s, "body": s}, ["body"]),
                              lambda a: Risk.WRITE, draft),
        "workflow_save": Tool("workflow_save", "Save a reusable workflow: a name, its objective and the steps that worked.",
                              _obj({"name": s, "objective": s, "steps": {"type": "array", "items": s}}, ["name", "objective"]),
                              lambda a: Risk.PERSONAL, wf_save),
        "workflow_run": Tool("workflow_run", "Run a saved workflow again as a mission, with this run's details.",
                             _obj({"name": s, "details": s}, ["name"]), lambda a: Risk.READ, wf_run),
        "knowledge_links": Tool("knowledge_links", "Show what a person or project is connected to (other people and "
                                "projects), and the notes, decisions and memories that link them.",
                                _obj({"name": s}, ["name"]), lambda a: Risk.READ, links),
        "improvement_proposals": Tool("improvement_proposals", "Ways Atlas could work better, from its own record of "
                                      "failing tools, self-test results, missions and computer health. Proposals "
                                      "only; Atlas never changes itself.", _obj({}, []), lambda a: Risk.READ,
                                      improve_tool),
        "tools_record": Tool("tools_record", "How often each tool has worked, and which have been unreliable lately.",
                             _obj({}, []), lambda a: Risk.READ, tools_record),
        "self_test": Tool("self_test", "Run Atlas's self-benchmark and report regressions.", _obj({}, []),
                          lambda a: Risk.READ, selftest),
    }
