"""Conversions, and the two file jobs that always preview before they change anything."""

from __future__ import annotations

import os
import time

import httpx
import pytest

from atlas_core.security import Risk
from atlas_core.toolpick import groups_for
from atlas_core.tools import ToolError
from atlas_core.tools.handy import Handy, build_handy_tools, convert_units


def test_units():
    assert round(convert_units(10, "km", "miles"), 3) == 6.214
    assert round(convert_units(100, "F", "C"), 2) == 37.78
    assert convert_units(1, "gb", "mb") == 1000
    with pytest.raises(ToolError):
        convert_units(1, "kg", "km")


@pytest.mark.asyncio
async def test_currency_uses_the_live_rate_and_never_guesses(tmp_path):
    ok = httpx.MockTransport(lambda r: httpx.Response(200, json={"result": "success", "time_last_update_utc": "Thu, 26 Nov 2026", "rates": {"TTD": 6.78}}))
    out = await build_handy_tools(Handy(tmp_path, tmp_path, ok))["convert"].run({"value": 100, "from": "usd", "to": "ttd"})
    assert "678.00 TTD" in out.output and "open.er-api.com" in out.output
    down = httpx.MockTransport(lambda r: httpx.Response(503))
    with pytest.raises(ToolError, match="Don't guess"):
        await build_handy_tools(Handy(tmp_path, tmp_path, down))["convert"].run({"value": 1, "from": "usd", "to": "ttd"})


@pytest.mark.asyncio
async def test_tidy_downloads_previews_then_moves_without_overwriting(tmp_path):
    dl = tmp_path / "Downloads"
    dl.mkdir()
    for name in ("photo.jpg", "bill.pdf", "song.mp3", "setup.exe", "notes.xyz", "big.crdownload"):
        (dl / name).write_text(name)
    (dl / "Pictures").mkdir()
    (dl / "Pictures" / "photo.jpg").write_text("older photo")
    tool = build_handy_tools(Handy(dl, tmp_path))["tidy_downloads"]
    assert tool.risk({}) == Risk.READ and tool.risk({"apply": True}) == Risk.DESTRUCTIVE
    prev = await tool.run({})
    assert prev.data["preview"] and "nothing moved yet" in prev.output and (dl / "bill.pdf").exists()
    done = await tool.run({"apply": True})
    assert done.data["moved"] == 5 and (dl / "Documents" / "bill.pdf").exists() and (dl / "Other" / "notes.xyz").exists()
    assert (dl / "Pictures" / "photo (2).jpg").read_text() == "photo.jpg"  # the old photo kept
    assert (dl / "Pictures" / "photo.jpg").read_text() == "older photo"
    assert (dl / "big.crdownload").exists()  # an unfinished download is left alone


@pytest.mark.asyncio
async def test_cleanup_only_old_temp_files_after_preview(tmp_path):
    temp = tmp_path / "Temp"
    (temp / "sub").mkdir(parents=True)
    (temp / "atlas-run").mkdir()
    old, new, mine = temp / "sub" / "old.log", temp / "new.log", temp / "atlas-run" / "keep.bin"
    for p in (old, new, mine):
        p.write_text("x" * 100)
    stale = time.time() - 5 * 86400
    os.utime(old, (stale, stale))
    os.utime(mine, (stale, stale))
    tool = build_handy_tools(Handy(tmp_path, temp))["cleanup_temp_files"]
    prev = await tool.run({})
    assert prev.data["files"] == 1 and old.exists()
    done = await tool.run({"apply": True})
    assert done.data["deleted"] == 1 and not old.exists() and new.exists() and mine.exists()


@pytest.mark.parametrize("text,group", [("convert 10 km to miles", "everyday"), ("tidy my downloads", "files"), ("free up space", "system")])
def test_routing(text, group):
    assert group in groups_for(text)
