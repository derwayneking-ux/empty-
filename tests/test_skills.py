"""Skills you can keep, share and teach: export and import (checked, shown), and a skill learned from what Atlas
really did."""

import asyncio
import json
import time

import pytest

from atlas import skills
from atlas.knowledge import Workflows
from atlas.tools import ToolError


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "ws").mkdir()
    return tmp_path


def test_export_and_import_on_another_computer(ws):
    mine = Workflows(ws / "a.json")
    mine.save("Weekly report", "Make the weekly report for {client}", ["Gather the numbers", "Write report.docx"])
    t = skills.build_skill_tools(mine, None, lambda: [])
    out = asyncio.run(t["skill_export"].run({"name": "Weekly report"})).output
    f = ws / "ws" / "Studio" / "Skills" / "Weekly report.atlas-skill.json"
    assert "Studio/Skills/Weekly report.atlas-skill.json" in out and json.loads(f.read_text())["blanks"] == ["client"]
    theirs = Workflows(ws / "b.json")
    t2 = skills.build_skill_tools(theirs, None, lambda: [])
    out = asyncio.run(t2["skill_import"].run({"file": "Studio/Skills/Weekly report.atlas-skill.json"})).output
    assert 'Added the skill "Weekly report"' in out and "untrusted" in out.lower() and "2. Write report.docx" in out
    assert theirs.get("weekly report")["steps"] == ["Gather the numbers", "Write report.docx"]
    for bad in ('{"format": "other"}', "not json", '{"format": "atlas-skill", "name": "x", "objective": 5}',
                json.dumps({"format": "atlas-skill", "name": "x", "objective": "y", "steps": ["s"] * 20})):
        with pytest.raises(ToolError):
            skills.from_file(bad)


def test_a_skill_from_what_atlas_really_did(ws):
    now = time.time()
    events = [{"at": now - 4000, "action": "tool.run", "detail": {"tool": "old_thing", "arguments": {}}},
              {"at": now - 60, "action": "tool.run", "detail": {"tool": "doc_read", "arguments": {"path": "Invoices/acme.pdf"}}},
              {"at": now - 50, "action": "approval.allowed", "detail": {"tool": "spend_add"}},
              {"at": now - 40, "action": "tool.run", "detail": {"tool": "spend_add", "arguments": {"amount": 250, "what": "ACME"}}},
              {"at": now - 30, "action": "tool.run", "detail": {"tool": "workflow_save", "arguments": {}}}]
    steps = skills.demonstration(events, now - 1800)
    assert steps == ['doc_read({"path": "Invoices/acme.pdf"})', 'spend_add({"amount": 250, "what": "ACME"})']
    seen = []

    async def ask_ai(system, prompt):
        seen.append(prompt)
        return json.dumps({"name": "Log an invoice", "objective": "Read {invoice file} and record its total as spending",
                           "steps": ["Read {invoice file}", "Add the total to spending"], "blanks": ["invoice file"]})

    flows = Workflows(ws / "w.json")
    t = skills.build_skill_tools(flows, ask_ai, lambda: events)
    out = asyncio.run(t["skill_from_demo"].run({"minutes": 30})).output
    assert 'Learned the skill "Log an invoice" from 2 step(s)' in out and "Blanks to fill in each time: invoice file" in out
    assert "doc_read" in seen[0] and "old_thing" not in seen[0]
    assert flows.get("Log an invoice")["steps"][0] == "Read {invoice file}"
    with pytest.raises(ToolError, match="no steps"):
        asyncio.run(skills.build_skill_tools(flows, ask_ai, lambda: [])["skill_from_demo"].run({}))
