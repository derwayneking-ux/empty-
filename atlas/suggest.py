"""Suggestions that wait quietly on Home, and how forward Atlas is (the proactivity dial).

Suggestions come from plain rules over what Atlas already keeps (calendar, to-dos, habits, goals, journal), not from
the AI, so they never invent anything and cost nothing. Each one comes with what to ask Atlas to act on it.

The dial (Settings):
- quiet: no suggestions, and computer-health alerts are only logged (reminders you set, watches you asked for and
  safety stops still show);
- normal: suggestions wait on Home; nothing pops up for them;
- eager: the same, and the first time each day the window also shows them as a message.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

LEVELS = ("quiet", "normal", "eager")


def _items(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def suggestions(data: Path, todos: list[dict[str, Any]], calendar: Any, now: datetime | None = None) -> list[dict[str, str]]:
    now = now or datetime.now()
    today = now.date()
    out: list[dict[str, str]] = []

    # today's calendar
    start = datetime.combine(today, datetime.min.time())
    events = [e for e in calendar.between(max(now, start), start + timedelta(days=1))]
    if events:
        first = events[0]
        when = "all day" if first.get("all_day") else datetime.fromisoformat(first["start"]).strftime("%H:%M")
        more = f" (and {len(events) - 1} more)" if len(events) > 1 else ""
        out.append({"kind": "calendar", "text": f"Today: {first['title']} at {when}{more}.",
                    "ask": "What's on my calendar today?"})

    # to-dos that have waited
    old = [t for t in todos if not t.get("done") and now.timestamp() - t.get("added", now.timestamp()) > 3 * 86400]
    if old:
        oldest = min(old, key=lambda t: t["added"])
        days = int((now.timestamp() - oldest["added"]) // 86400)
        out.append({"kind": "todo", "text": f"{len(old)} to-do{'s have' if len(old) > 1 else ' has'} waited more than "
                    f"3 days; the oldest ({days} days): {oldest['text']}.", "ask": "Show my to-do list."})

    # habit streaks at risk today
    habits = _items(data / "habits.json")
    days_by: dict[str, set[date]] = {}
    for h in habits:
        try:
            days_by.setdefault(h["habit"], set()).add(date.fromisoformat(h["day"]))
        except (KeyError, ValueError, TypeError):
            continue
    for name, days in sorted(days_by.items()):
        if today in days or today - timedelta(days=1) not in days:
            continue
        n, d = 0, today - timedelta(days=1)
        while d in days:
            n, d = n + 1, d - timedelta(days=1)
        if n >= 2:
            out.append({"kind": "habit", "text": f"Keep your {name} streak going ({n} days): not done today yet.",
                        "ask": f"I did {name} today."})

    # goals with no progress for a week
    latest: dict[str, dict[str, Any]] = {}
    for g in _items(data / "goals.json"):
        if isinstance(g.get("goal"), str):
            key = g["goal"].lower()
            latest[key] = {**latest.get(key, {}), **g, "goal": latest.get(key, {}).get("goal", g["goal"])}
    for g in latest.values():
        idle = (now.timestamp() - g.get("at", now.timestamp())) / 86400
        if not g.get("done") and idle >= 7:
            out.append({"kind": "goal", "text": f"No progress noted on \"{g['goal']}\" for {int(idle)} days "
                        f"({g.get('progress', 0)}% done).", "ask": f"Let's look at my goal: {g['goal']}."})

    # the journal, if the user keeps one
    journal = _items(data / "journal.json")
    if journal:
        idle = (now.timestamp() - max(j.get("at", 0) for j in journal)) / 86400
        if idle >= 7:
            out.append({"kind": "journal", "text": f"Nothing in your journal for {int(idle)} days.",
                        "ask": "I'd like to write in my journal."})
    return out[:8]


def health_alert_shown(level: str) -> bool:
    """Computer-health alerts pop up unless Atlas is set to quiet (they are logged either way)."""
    return level != "quiet"
