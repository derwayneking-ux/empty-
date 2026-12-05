"""Watching for changes, the debate, and specialist roles in missions."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from atlas import brains, builtin, llm
from atlas.config import Settings
from atlas.security import needs_approval
from atlas.server import create_app
from atlas.tools import ToolError
from atlas.watch import Watches, build_watch_tools

H = {"x-atlas-client": "1"}


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    return tmp_path


def run(coro):
    return asyncio.run(coro)


def test_watch_alerts_on_change_and_survives_errors(dirs):
    page = {"text": "Price: 100\nIn stock"}
    said = []

    async def reader(target):
        if page["text"] is None:
            raise ToolError("HTTP 503")
        return page["text"]

    w = Watches(dirs / "w.json", said.append, reader)
    item = run(w.add("https://shop.example/item", 30))
    assert item["every_minutes"] == 30
    assert run(w.check_due(item["checked"] + 60)) == []            # not due yet
    assert run(w.check_due(item["checked"] + 31 * 60)) == []       # due, unchanged
    page["text"] = "Price: 80\nIn stock"
    alerts = run(w.check_due(item["checked"] + 62 * 60))
    assert alerts and "1 line(s) added, 1 removed" in alerts[0] and "Price: 80" in alerts[0] and said == alerts
    page["text"] = None
    assert run(w.check_due(item["checked"] + 100 * 60)) == [] and w.all()[0]["error"] == "HTTP 503"
    assert w.remove(item["id"]) and w.all() == []


def test_watch_files_stay_in_atlas_folder_and_web_asks(dirs):
    (builtin.workspace() / "plan.txt").write_text("v1")
    said = []
    w = Watches(dirs / "w.json", said.append)
    run(w.add("plan.txt", 1))  # minimum is 5 minutes
    assert w.all()[0]["every_minutes"] == 5
    (builtin.workspace() / "plan.txt").write_text("v1\nv2")
    assert run(w.check_due(w.all()[0]["checked"] + 600)) and "plan.txt changed" in said[0]
    with pytest.raises(ToolError):
        run(w.add("../secret.txt"))
    t = build_watch_tools(w)
    assert needs_approval(t["watch_add"].risk({"target": "https://x.example"}))
    assert not needs_approval(t["watch_add"].risk({"target": "plan.txt"}))


def answers(table):
    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        text = table(provider, system, history[-1]["content"])
        return llm.Reply(text, [], {"role": "assistant", "content": text})
    return complete


def test_debate_has_two_rounds_then_a_judge(monkeypatch):
    seen = []

    def table(p, system, said):
        seen.append((p, system[:30]))
        if "in a debate" in system:
            assert "said:" in said and "Your first answer" in said
            return f"Revised answer: 42 (from {p})"
        if "lead a council" in system:
            assert "after the debate" in said
            return "42. Council: they converged on 42 after the debate."
        return {"anthropic": "42", "groq": "41"}[p]

    monkeypatch.setattr(llm, "complete", answers(table))
    r = run(brains.debate(Settings(keys={"anthropic": "a", "groq": "g"}), "sys", "6*7?"))
    assert r["rounds"] == 2 and "converged" in r["answer"]
    assert sum(1 for _, s in seen if s.startswith("You are in a debate")) == 2


def test_debate_through_chat(monkeypatch):
    def table(p, system, said):
        if "in a debate" in system:
            return "Revised answer: yes"
        if "lead a council" in system:
            return "Yes. Council: agreed after debate."
        return "yes"

    monkeypatch.setattr(llm, "complete", answers(table))
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/keys", headers=H, json={"provider": "groq", "key": "g" * 20})
        c.post("/api/keys", headers=H, json={"provider": "openai", "key": "sk-" + "o" * 20})
        r = c.post("/api/chat", headers=H, json={"text": "ok?", "debate": True}).json()
    assert "agreed after debate" in r["answer"] and r["brain"]["debate"] is True


def test_specialists_only_get_their_tools(monkeypatch):
    seen = {}

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        seen["tools"] = {t["name"] for t in tools}
        seen["first"] = history[0]["content"]
        return llm.Reply("RESULT: ok", [], {"role": "assistant", "content": "RESULT: ok"})

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/keys", headers=H, json={"provider": "groq", "key": "g" * 20})
        a = c.app.state.assistant
        run(a.work("find facts", "researcher"))
        assert "web_search" in seen["tools"] and "keyboard_type" not in seen["tools"] and "mission_start" not in seen["tools"]
        assert seen["first"].startswith("You are the research specialist")
        run(a.work("click things", "operator"))
        assert "keyboard_type" in seen["tools"] and "web_search" not in seen["tools"]
        run(a.work("anything", "generalist"))
        assert "keyboard_type" in seen["tools"] and "web_search" in seen["tools"]


def test_planner_roles_are_checked(dirs):
    from atlas.missions import Missions

    plan = json.dumps({"steps": [{"title": "a", "role": "researcher"}, {"title": "b", "role": "hacker"}]})
    roles = []

    async def ask(system, prompt):
        return plan if "plan missions" in system else json.dumps({"complete": True, "verdict": "ok", "missing": []})

    async def work(prompt, role="generalist"):
        roles.append(role)
        return "RESULT: x", [{"tool": "web_search", "ok": True}]

    async def go():
        d = Missions(dirs / "m", ask, work)
        m = d.start("obj")
        await d.tasks[m["id"]]
        return d.get(m["id"])

    m = run(go())
    assert roles == ["researcher", "generalist"] and m["steps"][1]["role"] == "generalist"
