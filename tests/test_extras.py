"""File versions and undo, document comparison, searching past conversations, Settings pages, the Guardian and
simulation mode."""

from __future__ import annotations

import asyncio
import json
import sys

import pytest
from fastapi.testclient import TestClient

from atlas import builtin, extras, llm, productivity
from atlas.extras import Guardian, build_extra_tools
from atlas.security import needs_approval
from atlas.server import create_app
from atlas.tools import ToolError

H = {"x-atlas-client": "1"}


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))


def run(coro):
    return asyncio.run(coro)


def test_every_overwrite_can_be_undone():
    tools = {**builtin.build_builtin_tools(builtin.Memory(builtin.workspace() / "m.json")), **build_extra_tools(lambda: [])}
    run(tools["files_write"].run({"path": "notes.txt", "content": "first"}))
    out = run(tools["files_write"].run({"path": "notes.txt", "content": "second"})).output
    assert "previous version was kept" in out
    vs = run(tools["files_versions"].run({"path": "notes.txt"})).data["versions"]
    assert len(vs) == 1
    run(tools["files_restore"].run({"path": "notes.txt", "version": vs[0]["id"]}))
    assert (builtin.workspace() / "notes.txt").read_text() == "first"
    assert len(builtin.versions(builtin.workspace() / "notes.txt")) == 2  # the restore itself can be undone
    for bad in ["../x", "nope", ""]:
        with pytest.raises(ToolError):
            run(tools["files_restore"].run({"path": "notes.txt", "version": bad}))
    assert needs_approval(tools["files_restore"].risk({})) and not needs_approval(tools["files_versions"].risk({}))


def test_documents_keep_their_old_versions_too():
    productivity.make_word("report", "v1", "Old text")
    productivity.make_word("report", "v2", "New text")
    assert len(builtin.versions(builtin.workspace() / "report.docx")) == 1


def test_compare_documents():
    productivity.make_word("a", "Plan", "- buy milk\n- call Sam")
    productivity.make_word("b", "Plan", "- buy milk\n- call Alex\n- book flight")
    out = extras.compare_documents("a.docx", "b.docx")
    assert "2 line(s) added and 1 removed" in out and "+call Alex" in out and "-call Sam" in out
    assert extras.compare_documents("a.docx", "a.docx") == "The two documents have the same text."


def test_search_past_conversations(monkeypatch):
    replies = iter(["Lisbon is lovely in spring.", "Noted."])

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        t = next(replies)
        return llm.Reply(t, [], {"role": "assistant", "content": t})

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/keys", headers=H, json={"provider": "groq", "key": "g" * 20})
        c.post("/api/chat", headers=H, json={"text": "When should I visit Lisbon?"})
        c.post("/api/chat/reset", headers=H)  # archived
        c.post("/api/chat", headers=H, json={"text": "something else"})
    hits = extras.search_conversations("lisbon spring", [])
    assert hits and hits[0]["text"] == "Lisbon is lovely in spring." and hits[0]["role"] == "assistant"
    with pytest.raises(ToolError):
        extras.search_conversations(" ", [])


def test_settings_pages():
    tools = build_extra_tools(lambda: [])
    assert needs_approval(tools["settings_open"].risk({}))
    with pytest.raises(ToolError, match="Known Settings pages"):
        extras.open_settings("nonsense")
    if sys.platform != "win32":
        with pytest.raises(ToolError, match="Windows only"):
            extras.open_settings("display")


def test_guardian_alerts_once_per_problem():
    state = {"disk": "ok"}
    said = []

    def check():
        return [{"level": state["disk"], "check": "Disk space", "found": "C:\\ is 97% full", "fix": "Clean up."},
                {"level": "ok", "check": "Memory", "found": "fine", "fix": ""}]

    g = Guardian(said.append, check=check)
    assert g.run_once() == []
    state["disk"] = "problem"
    assert g.run_once() == ["Disk space: C:\\ is 97% full Clean up."]
    assert g.run_once() == []          # not repeated while it stays bad
    state["disk"] = "ok"
    g.run_once()
    state["disk"] = "warning"
    assert len(g.run_once()) == 1      # raised again after it was fine
    assert len(said) == 2


def test_simulation_mode_does_nothing_that_needs_permission(monkeypatch):
    calls = iter([llm.Reply("", [llm.ToolCall("c1", "files_write", {"path": "x.txt", "content": "hi"})],
                            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
                             "function": {"name": "files_write", "arguments": '{"path": "x.txt", "content": "hi"}'}}]}),
                  llm.Reply("Simulated.", [], {"role": "assistant", "content": "Simulated."})])
    seen = []

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        seen.append(json.loads(json.dumps(history)))
        return next(calls)

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/keys", headers=H, json={"provider": "groq", "key": "g" * 20})
        c.post("/api/settings", headers=H, json={"simulate": True})
        r = c.post("/api/chat", headers=H, json={"text": "save x"}).json()
        assert r["answer"] == "Simulated." and c.get("/api/approvals").json() == []
        assert not (builtin.workspace() / "x.txt").exists()
        assert any(e["action"] == "tool.simulated" for e in c.get("/api/activity").json())
    tool_msg = [m for m in seen[-1] if m["role"] == "tool"][0]["content"]
    assert tool_msg.startswith("SIMULATION (nothing was done): this would save the file")
