"""'Watch me do this': only app, window and control names are noted (never typing or password fields), grouped into
steps and saved as a workflow."""

import asyncio

import pytest

from atlas.tools import ToolError
from atlas.watchme import WatchMe, build_watch_me_tools, steps_from


def test_steps_are_grouped_by_window_and_skip_atlas():
    seen = [{"app": "msedge", "window": "Atlas", "control": "Chat", "kind": "edit"},
            {"app": "EXCEL", "window": "Budget.xlsx", "control": "File", "kind": "menu item"},
            {"app": "EXCEL", "window": "Budget.xlsx", "control": "Save As", "kind": "menu item"},
            {"app": "EXCEL", "window": "Save As", "control": "File name", "kind": "edit"},
            {"app": "EXCEL", "window": "Save As", "control": "Save", "kind": "button"}]
    assert steps_from(seen) == ["In EXCEL (Budget.xlsx): 'File', then 'Save As'",
                                "In EXCEL (Save As): 'File name', then 'Save'"]
    many = [{"app": f"app{i}", "window": "w", "control": "", "kind": ""} for i in range(20)]
    out = steps_from(many)
    assert len(out) == 8 and "more windows" in out[-2] and out[-1].startswith("In app19")


def test_watching_then_saving_a_workflow():
    frames = iter([{"app": "notepad", "window": "notes.txt", "control": "Text editor", "kind": "document"},
                   {"app": "notepad", "window": "Save As", "control": "Save", "kind": "button"}])
    saved = []

    async def go():
        w = WatchMe(lambda: next(frames, None), every=0.01)
        tools = build_watch_me_tools(w, lambda n, o, s: saved.append((n, s)) or {"name": n})
        await tools["watch_me_start"].run({})
        with pytest.raises(ToolError, match="already watching"):
            await tools["watch_me_start"].run({})
        await asyncio.sleep(0.1)
        r = await tools["watch_me_stop"].run({"name": "Save my notes"})
        with pytest.raises(ToolError, match="not watching"):
            await tools["watch_me_stop"].run({})
        return r

    r = asyncio.run(go())
    assert saved == [("Save my notes", ["In notepad (notes.txt): 'Text editor'", "In notepad (Save As): 'Save'"])]
    assert "never" not in r.output and "Saved as the workflow" in r.output
