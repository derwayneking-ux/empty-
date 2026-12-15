"""A watch the user asked for is not removed by the brain unless the user asked to stop one."""

import asyncio

import pytest

from atlas import builtin
from atlas.tools import ToolError
from atlas.watch import Watches, build_watch_tools


def test_a_watch_stays_unless_the_user_asks_to_stop(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "notes.txt").write_text("x")
    t = build_watch_tools(Watches(tmp_path / "watches.json", lambda *a, **k: None))

    async def go(said, steps):
        token = builtin.USER_TEXT.set(said)
        try:
            return [await step() for step in steps]
        finally:
            builtin.USER_TEXT.reset(token)

    added = asyncio.run(go("Watch notes.txt and alert me when it changes.",
                           [lambda: t["watch_add"].run({"target": "notes.txt"})]))[0].output
    wid = added.split("(id ")[1].split(")")[0]
    with pytest.raises(ToolError, match="did not ask to stop"):
        asyncio.run(go("Watch notes.txt and alert me when it changes.", [lambda: t["watch_remove"].run({"id": wid})]))
    assert wid in asyncio.run(t["watch_list"].run({})).output
    out = asyncio.run(go("Stop watching notes.txt", [lambda: t["watch_remove"].run({"id": wid})]))[0].output
    assert out == "Stopped watching."
