"""One-off tasks at a set time: scheduled, listed, cancelled, run once when due, skipped when far too late."""

import datetime as dt
import time

import pytest

from atlas_core.db import Database
from atlas_core.routines import Routines, build_routine_tools
from atlas_core.toolpick import groups_for
from atlas_core.tools import ToolError


@pytest.fixture()
def rt(tmp_path):
    return Routines(Database(tmp_path / "r.db"))


async def test_schedule_list_cancel_and_run_once(rt):
    tools = build_routine_tools(rt)
    soon = dt.datetime.now() + dt.timedelta(minutes=5)
    r = await tools["task_later"].run({"task": "check flights to Miami", "at": soon.strftime("%Y-%m-%d %H:%M")})
    assert r.ok and "check flights to Miami" in r.output
    other = await tools["task_later"].run({"task": "water the plants", "at": soon.strftime("%Y-%m-%d %H:%M")})
    assert "water the plants" in (await tools["task_later_list"].run({})).output
    assert (await tools["task_later_cancel"].run({"id": other.data["later"]["id"]})).ok
    assert "water" not in (await tools["task_later_list"].run({})).output
    assert rt.later_due(time.time()) == []  # not yet
    due = rt.later_due(soon.timestamp() + 1)
    assert [t["objective"] for t in due] == ["check flights to Miami"]
    assert rt.later_due(soon.timestamp() + 60) == []  # only once


async def test_past_times_and_far_too_late(rt):
    tools = build_routine_tools(rt)
    with pytest.raises(ToolError, match="already passed"):
        await tools["task_later"].run({"task": "x", "at": "2020-01-01 10:00"})
    with pytest.raises(ToolError, match="YYYY-MM-DD"):
        await tools["task_later"].run({"task": "x", "at": "tomorrow"})
    at = dt.datetime.now() + dt.timedelta(minutes=1)
    rt.later_add("old one", at)
    assert rt.later_due(at.timestamp() + 7 * 3600) == []  # the PC was off for 7 hours: missed, not run late
    assert rt.later_all()[-1]["state"] == "missed"


def test_time_words_offer_the_tool():
    assert "routines" in groups_for("at 6 pm check flights to Miami and tell me")
    assert "routines" in groups_for("schedule a news check for tonight")
