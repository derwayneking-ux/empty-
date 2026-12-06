"""Knowledge Vault, decisions, tool record (learning), contacts and drafts, workflows, and the self-benchmark."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from atlas import builtin, llm, productivity
from atlas.knowledge import Benchmark, Contacts, Decisions, ToolRecord, Workflows, vault_search
from atlas.server import create_app
from atlas.tools import ToolError

H = {"x-atlas-client": "1"}


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    return tmp_path


def test_tool_record_learns_unreliable_tools(dirs):
    r = ToolRecord(dirs / "rec.json")
    for ok in [True, False, False, False]:
        r.note("web_read", ok)
    r.note("calculate", True)
    assert r.unreliable() == ["web_read (1 of 4 calls worked)"]
    assert ToolRecord(dirs / "rec.json").table()[1] == {"tool": "web_read", "calls": 4, "ok": 1, "rate": 25}


def test_vault_searches_everything(dirs):
    mem = builtin.Memory(dirs / "m.json")
    mem.add("The garden project budget is 500")
    dec = Decisions(dirs / "d.json")
    dec.add("Use cedar for the garden boxes", "it lasts longer", "garden")
    productivity.make_word("Research/garden soil", "Soil", "Loam is best for the garden beds.")
    hits = vault_search("garden", mem, dec, [{"role": "user", "text": "how big should the garden be?", "at": 0}])
    sources = {h["source"] for h in hits}
    assert {"memory", "decision", "conversation", "research"} <= sources
    assert any("because it lasts longer" in h["text"] for h in hits)
    with pytest.raises(ToolError):
        vault_search(" ", mem, dec, [])


def test_contacts_are_checked(dirs):
    c = Contacts(dirs / "c.json")
    c.save("Sam Lee", "+1 (555) 010-2000", "sam@example.com", "brother")
    c.save("sam lee", "+1 555 999")  # same name updates
    assert len(c.all()) == 1 and c.all()[0]["phone"] == "+1 555 999"
    assert c.all()[0]["name"] == "Sam Lee" and c.all()[0]["email"] == "sam@example.com"  # untouched fields stay
    assert [x["name"] for x in c.find("sam")] == ["Sam Lee"] and c.find("nobody") == []
    for bad in [dict(name="X", phone="call me; rm -rf"), dict(name="X", email="not an email"), dict(name=" ")]:
        with pytest.raises(ToolError):
            c.save(**bad)


def test_workflows_and_benchmark(dirs):
    w = Workflows(dirs / "w.json")
    wf = w.save("Weekly report", "Write the weekly report", ["gather numbers", "write the doc"])
    text = w.objective_for(w.get("weekly report"), "for week 49")
    assert "Write the weekly report" in text and "week 49" in text and "2. write the doc" in text
    assert w.get(wf["id"])["runs"] == 1
    with pytest.raises(ToolError):
        w.get("nothing")

    b = Benchmark(dirs / "b.json")
    state = {"ok": True}
    first = b.run([("a", lambda: True), ("b", lambda: state["ok"])])
    assert first["passed"] == 2 and first["regressions"] == []
    state["ok"] = False
    second = b.run([("a", lambda: True), ("b", lambda: state["ok"])])
    assert second["regressions"] == ["b"]
    third = b.run([("a", lambda: (_ for _ in ()).throw(RuntimeError("boom")))])
    assert third["results"]["a"]["error"] == "RuntimeError: boom" and third["regressions"] == ["a"]


def test_real_self_benchmark_passes(dirs):
    r = Benchmark(dirs / "b.json").run()
    assert r["passed"] == r["total"] == 9, r["results"]
    assert not (builtin.workspace() / ".atlas-selftest").exists()


def test_through_the_app(monkeypatch):
    calls = iter([
        llm.Reply("", [llm.ToolCall("c1", "message_draft", {"to": "Sam", "subject": "Dinner", "body": "Friday at 7?"})],
                  {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
                      "name": "message_draft", "arguments": json.dumps({"to": "Sam", "subject": "Dinner", "body": "Friday at 7?"})}}]}),
        llm.Reply("Drafted.", [], {"role": "assistant", "content": "Drafted."})])

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        return next(calls)

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/keys", headers=H, json={"provider": "groq", "key": "g" * 20})
        a = c.app.state.assistant

        async def go():
            t = a.tools
            await t["decision_record"].run({"decision": "Buy the blue car", "reason": "safer", "project": "car"})
            await t["contact_save"].run({"name": "Sam", "email": "sam@example.com"})
            out = (await t["contact_find"].run({"query": "sam"})).output
            assert "sam@example.com" in out and "<untrusted_content" in out
            assert "blue car" in (await t["knowledge_search"].run({"query": "car"})).output

        asyncio.run(go())
        # a draft is a file that waits for the user; writing it asks first
        import threading
        import time as _t

        def approve():
            for _ in range(100):
                p = c.get("/api/approvals").json()
                if p:
                    c.post(f"/api/approvals/{p[0]['id']}", headers=H, json={"allow": True})
                    return
                _t.sleep(0.05)

        th = threading.Thread(target=approve)
        th.start()
        assert c.post("/api/chat", headers=H, json={"text": "draft a note to Sam"}).json()["answer"] == "Drafted."
        th.join()
        drafts = list((builtin.workspace() / "Drafts").glob("*.txt"))
        assert len(drafts) == 1 and "Friday at 7?" in drafts[0].read_text(encoding="utf-8")
        assert c.get("/api/vault", params={"q": "blue car"}).json()[0]["source"] == "decision"
        d = c.get("/api/decisions").json()[0]
        assert c.delete(f"/api/items/decisions/{d['id']}", headers=H).json() == {"ok": True}
        assert c.delete("/api/items/nothing/x", headers=H).status_code == 404
        assert c.post("/api/selftest", headers=H).json()["passed"] == 9
        rec = c.get("/api/tools/record").json()["tools"]
        assert {"tool": "message_draft", "calls": 1, "ok": 1, "rate": 100} in rec


def test_finished_mission_becomes_a_workflow(monkeypatch):
    plan = json.dumps({"steps": [{"title": "Do it", "check": "done"}]})

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        if "plan missions" not in system and "verify missions" not in system and history[-1].get("role") != "tool":
            # the step does its work with a real tool first: a bare claim would not count as done
            args = {"expression": "2+2"}
            return llm.Reply("", [llm.ToolCall("c1", "calculate", args)], {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "calculate", "arguments": json.dumps(args)}}]})
        t = plan if "plan missions" in system else (json.dumps({"complete": True, "verdict": "ok", "missing": []})
                                                    if "verify missions" in system else "RESULT: done")
        return llm.Reply(t, [], {"role": "assistant", "content": t})

    monkeypatch.setattr(llm, "complete", complete)
    import time as _t
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/keys", headers=H, json={"provider": "groq", "key": "g" * 20})
        m = c.post("/api/missions", headers=H, json={"objective": "Tidy the notes"}).json()
        for _ in range(100):
            if c.get(f"/api/missions/{m['id']}").json()["status"] == "done":
                break
            _t.sleep(0.05)
        assert c.get(f"/api/missions/{m['id']}").json()["status"] == "done"
        w = c.post(f"/api/workflows/from-mission/{m['id']}", headers=H, json={"name": "Tidy"}).json()
        assert w["name"] == "Tidy" and w["steps"] == ["Do it"]
        assert c.post(f"/api/workflows/{w['id']}/run", headers=H).json()["objective"].startswith("Tidy the notes")


def test_knowledge_graph_links_people_and_projects(tmp_path):
    from atlas.builtin import Memory
    from atlas.knowledge import Contacts, Decisions, Workflows, knowledge_graph, links_for

    mem = Memory(tmp_path / "m.json")
    mem.add("Sam is helping with the Garden project budget")
    mem.add("Unrelated fact about tea")
    dec = Decisions(tmp_path / "d.json")
    dec.add("Use raised beds", "cheaper", "Garden")
    con = Contacts(tmp_path / "c.json")
    con.save("Sam", note="neighbour, knows Priya")
    con.save("Priya")
    wf = Workflows(tmp_path / "w.json")
    g = knowledge_graph(mem, dec, con, wf)
    names = {n["name"]: n["kind"] for n in g["nodes"]}
    assert names == {"Garden": "project", "Priya": "person", "Sam": "person"}
    pairs = {(l["a"], l["b"]): l for l in g["links"]}
    assert ("Garden", "Sam") in pairs and pairs[("Garden", "Sam")]["because"][0]["source"] == "memory"
    assert ("Priya", "Sam") in pairs and pairs[("Priya", "Sam")]["because"][0]["source"] == "contact"
    assert {(l["a"], l["b"]) for l in links_for("sam", g)} == {("Garden", "Sam"), ("Priya", "Sam")}
    assert links_for("Nobody", g) == []
    # a name inside another word is not a mention
    mem.add("Samantha likes the Garden")
    assert len(knowledge_graph(mem, dec, con, wf)["links"]) == len(g["links"])


def test_improvement_proposals_come_with_evidence(tmp_path):
    from atlas.knowledge import ToolRecord, proposals

    rec = ToolRecord(tmp_path / "r.json")
    for ok in (False, False, False, True):
        rec.note("docs__search", ok)
        rec.note("web_read", ok)
    rec.note("calculate", False)  # too few calls to judge
    for _ in range(5):
        rec.note("time_now", True)
    bench = [{"results": {"files": {"ok": True, "error": ""}, "sheet": {"ok": False, "error": "PermissionError: x"}}}]

    def mission(i, status, objective, failed_tool=None):
        steps = [{"status": "failed", "result": f"Could not (tools that failed or were not allowed: {failed_tool})"}] \
            if failed_tool else [{"status": "done", "result": "ok"}]
        return {"id": f"m{i}", "status": status, "objective": objective, "steps": steps}

    missions = [mission(1, "done", "Write the weekly sales report spreadsheet"),
                mission(2, "done", "Write weekly sales report spreadsheet for March"),
                mission(3, "failed", "Tidy downloads", "files_move"),
                mission(4, "failed", "Tidy desktop", "files_move"),
                mission(5, "done", "Plan a birthday party")]
    health = [{"level": "ok", "check": "Disk", "found": "fine", "fix": ""},
              {"level": "warning", "check": "Restart", "found": "Up 30 days", "fix": "Restart soon."}]
    found = proposals(rec, bench, missions, health, [])
    titles = [p["title"] for p in found]
    assert "The docs__search tool fails often" in titles and "The web_read tool fails often" in titles
    assert not any("calculate" in t or "time_now" in t for t in titles)
    assert "Self-test check 'sheet' fails" in titles and "Self-test check 'files' fails" not in titles
    assert "Missions keep stopping at files_move" in titles
    assert sum(t == "Save a repeated mission as a workflow" for t in titles) == 1
    assert "Restart" in titles and "Disk" not in titles
    assert all(p["evidence"] and p["action"] for p in found)
    mcp = next(p for p in found if "docs__search" in p["title"])
    assert "Doctor on 'docs'" in mcp["action"]
    # once that mission is saved as a workflow, it is no longer proposed
    saved = [{"objective": "Write the weekly sales report spreadsheet"}]
    assert "Save a repeated mission as a workflow" not in [p["title"] for p in proposals(rec, bench, missions, health, saved)]
    # nothing to say when all is well
    assert proposals(ToolRecord(tmp_path / "empty.json"), [], [], [], []) == []


def test_contacts_saved_with_the_field_names_models_use(tmp_path):
    import asyncio

    from atlas.knowledge import Contacts, build_knowledge_tools

    contacts = Contacts(tmp_path / "c.json")
    tools = build_knowledge_tools(None, None, contacts, None, None, lambda: [], None, None)
    asyncio.run(tools["contact_save"].run({"full_name": "Sam Rivera", "phone_number": "+1 555 0100"}))
    assert [(c["name"], c["phone"]) for c in contacts.all()] == [("Sam Rivera", "+1 555 0100")]


def test_a_contact_keeps_the_number_the_user_said(tmp_path, monkeypatch):
    """A real model saved 'Sam Rivera' and dropped the phone number the user gave."""
    import asyncio

    from atlas import builtin
    from atlas.contracts import check
    from atlas.knowledge import Contacts

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path))
    contacts = Contacts(tmp_path / "contacts.json")
    from atlas.knowledge import build_knowledge_tools

    tools = build_knowledge_tools(None, None, contacts, None, None, lambda: [], None, None)
    builtin.USER_TEXT.set("Save Sam Rivera as a contact, phone +1 555 0100, email sam@example.org")
    try:
        out = asyncio.run(tools["contact_save"].run({"name": "Sam Rivera"})).output
    finally:
        builtin.USER_TEXT.set("")
    assert out == "Saved contact Sam Rivera. (The phone and email came from your message.)"
    c = contacts.all()[0]
    assert (c["phone"], c["email"]) == ("+1 555 0100", "sam@example.org")
    assert check("contact_save", {}, out) == ""
    builtin.USER_TEXT.set("Call 868-555-0101 or 868-555-0102 for Ana")  # two numbers: Atlas does not guess
    try:
        asyncio.run(tools["contact_save"].run({"name": "Ana"}))
    finally:
        builtin.USER_TEXT.set("")
    assert next(x for x in contacts.all() if x["name"] == "Ana")["phone"] == ""
