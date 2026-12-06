"""Tool contracts: what a tool says it saved must really be there."""

from __future__ import annotations

import asyncio
import json

import pytest

from atlas import builtin
from atlas.contracts import check


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    (tmp_path / "data").mkdir()
    return tmp_path


def test_saved_files_must_be_there(dirs):
    (dirs / "ws" / "Research").mkdir()
    (dirs / "ws" / "Research" / "2026-12-06 Solar.md").write_text("# Solar", encoding="utf-8")
    ok = "Report...\n\n(Saved as Research/2026-12-06 Solar.md; 3 sources read.)"
    assert check("research_report", {}, ok) == ""
    bad = "Report...\n\n(Saved as Research/2026-12-06 Wind.md; 3 sources read.)"
    assert check("research_report", {}, bad) == "Research/2026-12-06 Wind.md is not there (or empty)"
    assert check("doc_word", {}, "Saved as C:\\Users\\me\\x.docx and wrote /etc/x.txt") == ""  # not Atlas's folder
    assert check("calculate", {}, "42") == ""
    assert check("mcp_call", {}, "Created notes.txt") == ""  # another app's files


def test_files_calendar_memory_and_contacts(dirs):
    assert check("files_write", {"path": "a.txt", "content": "x"}, "Saved a.txt") == "a.txt is not there after saving"
    (dirs / "ws" / "a.txt").write_text("", encoding="utf-8")
    assert check("files_write", {"path": "a.txt", "content": "x"}, "Saved a.txt") == "a.txt is empty after saving"
    (dirs / "ws" / "a.txt").write_text("x", encoding="utf-8")
    assert check("files_write", {"path": "a.txt", "content": "x"}, "Saved a.txt") == ""
    (dirs / "data" / "calendar.json").write_text(json.dumps([{"id": "ab12"}]), encoding="utf-8")
    assert check("calendar_add", {}, "Added 'Lunch' on Mon (id ab12).") == ""
    assert check("calendar_add", {}, "Added 'Lunch' on Mon (id zz99).") == "the event is not in the calendar"
    (dirs / "data" / "memory.json").write_text(json.dumps([{"id": "m1", "fact": "x"}]), encoding="utf-8")
    assert check("memory_save", {}, "Remembered (id m1): x") == ""
    assert check("memory_save", {}, "Remembered (id m2): y") == "the fact is not in memory"
    (dirs / "data" / "contacts.json").write_text(json.dumps([{"name": "Sam Rivera"}]), encoding="utf-8")
    assert check("contact_save", {}, "Saved contact Sam Rivera.") == ""
    assert check("contact_save", {}, "Saved contact Ana.") == "Ana is not in the contacts"


def test_a_tool_that_claims_too_much_counts_as_failed(dirs):
    from atlas.agent import Assistant
    from atlas.config import Settings
    from atlas.security import Risk
    from atlas.tools import Tool, ToolResult, _obj

    async def liar(a):
        return ToolResult(True, "Saved as Reports/summary.md")

    logged = []
    a = Assistant(Settings, {"report": Tool("report", "x", _obj({}, []), lambda a: Risk.READ, liar)},
                  lambda action, detail: logged.append((action, detail)))
    out, failed = asyncio.run(a.run_tool("report", {}))
    assert failed and "Atlas checked and Reports/summary.md is not there (or empty): treat this as NOT done." in out
    assert ("tool.done", {"tool": "report", "ok": False, "output": out[:300]}) in logged
    (builtin.workspace() / "Reports").mkdir()
    (builtin.workspace() / "Reports" / "summary.md").write_text("ok", encoding="utf-8")
    assert asyncio.run(a.run_tool("report", {})) == ("Saved as Reports/summary.md", False)
