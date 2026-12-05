import asyncio

import pytest

from atlas import builtin, productivity
from atlas.tools import ToolError


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "ws"


def write(path, text):
    tools = builtin.build_builtin_tools(builtin.Memory(builtin.data_dir() / "m.json"))
    return asyncio.run(tools["files_write"].run({"path": path, "content": text}))


def test_undo_reverses_changes_newest_first(ws):
    write("notes.txt", "first")
    write("notes.txt", "second")
    productivity.move("notes.txt", "Archive/notes.txt")
    productivity.make_sheet("budget", [["a"], [1]])
    assert [c["what"] for c in builtin.changes()] == [
        "created budget.xlsx", "moved notes.txt to Archive/notes.txt", "replaced notes.txt", "created notes.txt"]

    assert "Removed budget.xlsx" in builtin.undo_last() and not (ws / "budget.xlsx").exists()
    assert "back to notes.txt" in builtin.undo_last()
    assert (ws / "notes.txt").read_text(encoding="utf-8") == "second" and not (ws / "Archive/notes.txt").exists()
    assert "earlier version" in builtin.undo_last() and (ws / "notes.txt").read_text(encoding="utf-8") == "first"
    assert "Removed notes.txt" in builtin.undo_last() and not (ws / "notes.txt").exists()
    with pytest.raises(ToolError, match="nothing to undo"):
        builtin.undo_last()
    # nothing was lost: every content that undo replaced or removed is still a kept version
    kept = {(builtin._versions_dir(ws / "notes.txt") / v["id"]).read_text(encoding="utf-8") for v in builtin.versions(ws / "notes.txt")}
    assert {"first", "second"} <= kept


def test_undo_never_overwrites(ws):
    write("a.txt", "A")
    productivity.move("a.txt", "b.txt")
    (ws / "a.txt").write_text("someone made a new a.txt")
    with pytest.raises(ToolError, match="never overwrites"):
        builtin.undo_last()
    assert (ws / "a.txt").read_text(encoding="utf-8") == "someone made a new a.txt" and (ws / "b.txt").read_text(encoding="utf-8") == "A"
    assert builtin.changes()[0]["what"] == "moved a.txt to b.txt"  # still there to retry once the way is clear
    (ws / "a.txt").unlink()
    builtin.undo_last()
    assert (ws / "a.txt").read_text(encoding="utf-8") == "A"


def test_self_test_scratch_files_are_not_in_the_undo_list(ws):
    from atlas.knowledge import Benchmark

    Benchmark(builtin.data_dir() / "b.json").run()
    assert builtin.changes() == []


def test_undo_asks_and_listing_does_not():
    from atlas.extras import build_extra_tools
    from atlas.security import Risk, needs_approval

    t = build_extra_tools(lambda: [])
    assert needs_approval(t["undo_last"].risk({})) and t["undo_list"].risk({}) is Risk.READ
