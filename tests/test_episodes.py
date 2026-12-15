"""Memory of events: what happened on a day, from the conversations, the activity log, file changes and missions."""

import json
import time
from datetime import date, datetime, timedelta

import pytest

from atlas import episodes
from atlas.tools import ToolError


def test_days_looking_back():
    today = date(2026, 12, 15)  # a Tuesday
    pd = episodes.past_day
    assert pd("yesterday", today) == date(2026, 12, 14) and pd("today", today) == today
    assert pd("last Tuesday", today) == date(2026, 12, 8) and pd("friday", today) == date(2026, 12, 11)
    assert pd("3 days ago", today) == date(2026, 12, 12) and pd("a week ago", today) == date(2026, 12, 8)
    assert pd("8 Dec", today) == date(2026, 12, 8) and pd("December 20", today) == date(2025, 12, 20)  # not ahead
    assert pd("2026-11-30", today) == date(2026, 11, 30)
    with pytest.raises(ToolError):
        pd("sometime", today)


def test_a_day_pulled_together(tmp_path):
    d = date.today() - timedelta(days=1)
    at = datetime.combine(d, datetime.min.time()).timestamp() + 10 * 3600
    (tmp_path / "conversations").mkdir()
    (tmp_path / "conversations" / "x.json").write_text(json.dumps([
        {"role": "user", "text": "Plan the carnival budget", "at": at}, {"role": "assistant", "text": "Sure", "at": at + 5},
        {"role": "user", "text": "Something from the day before", "at": at - 86400}]))
    (tmp_path / "undo.json").write_text(json.dumps([{"op": "write", "path": "budget.xlsx", "at": at + 60}]))
    (tmp_path / "missions").mkdir()
    (tmp_path / "missions" / "m.json").write_text(json.dumps({"objective": "Price the costumes", "status": "done", "created": at + 100}))
    activity = [{"at": at + 30, "action": "tool.run", "detail": {"tool": "doc_sheet"}},
                {"at": at + 40, "action": "tool.run", "detail": {"tool": "web_search"}},
                {"at": at + 50, "action": "tool.run", "detail": {"tool": "web_search"}},
                {"at": at + 70, "action": "approval.denied", "detail": {"tool": "email_send"}},
                {"at": time.time(), "action": "tool.run", "detail": {"tool": "today_only"}}]
    ep = episodes.episode(d, tmp_path, activity, [])
    assert ep["said"] == ["Plan the carnival budget"] and ep["tools"] == {"web_search": 2, "doc_sheet": 1}
    text = episodes.describe(ep)
    assert "web search ×2" in text and "budget.xlsx" in text and "Price the costumes (done)" in text and "said no 1" in text
    assert "today_only" not in text
    empty = episodes.describe(episodes.episode(d - timedelta(days=30), tmp_path, activity, []))
    assert empty.startswith("Nothing is recorded")
