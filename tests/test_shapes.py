"""Predictable tool output: promised shapes are kept (run for real), the checker finds what does not fit, and a
mismatch is noted in the activity log without losing the answer."""

import asyncio
import json

from atlas import shapes
from atlas.tools import ToolResult, check_shape


def test_the_checker():
    sch = shapes.OUTPUTS["files_list"]
    assert check_shape(sch, {"folder": ".", "items": [{"name": "a.txt", "folder": False, "bytes": 3}]}) == []
    bad = check_shape(sch, {"folder": ".", "items": [{"name": "a.txt", "folder": "no", "bytes": 3.5}]})
    assert bad == ["data.items[0].folder should be boolean, not str", "data.items[0].bytes should be integer, not float"]
    assert check_shape(shapes.OUTPUTS["calculate"], {"value": True}) == ["data.expression is missing",
                                                                         "data.value should be number, not bool"]
    assert check_shape(shapes.OUTPUTS["receipt_scan"], {"shop": "x", "date": None, "total": None}) == []


def test_promised_shapes_are_kept_for_real(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws" / "Notes").mkdir(parents=True)
    (tmp_path / "ws" / "a.txt").write_text("abc")
    app = create_app()
    tools = app.state.assistant.tools
    assert all(tools[n].output is not None for n in shapes.OUTPUTS if n in tools)
    for name, args in (("calculate", {"expression": "12.5 * 4"}), ("time_now", {}), ("files_list", {}),
                       ("system_status", {})):
        res = asyncio.run(tools[name].run(args))
        assert check_shape(tools[name].output, res.data) == [], name


def test_a_mismatch_is_noted_not_fatal(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    app = create_app()
    a = app.state.assistant
    real = a.tools["calculate"].run

    async def wrong(args):
        r = await real(args)
        return ToolResult(True, r.output, {"value": "four"})

    a.tools["calculate"].run = wrong
    out, err = asyncio.run(a.run_tool("calculate", {"expression": "2+2"}))
    assert not err and out == "2+2 = 4"
    log = [json.loads(x) for x in (tmp_path / "data" / "activity.log").read_text().splitlines()]
    assert any(e["action"] == "tool.shape" and e["detail"]["tool"] == "calculate" for e in log)
