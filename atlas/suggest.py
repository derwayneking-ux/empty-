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


def _words(text: str) -> frozenset[str]:
    import re

    stop = {"the", "a", "an", "my", "me", "please", "can", "you", "and", "for", "to", "of", "in", "on", "what", "is",
            "it", "i", "atlas", "with", "this", "that", "could", "would", "about", "again", "now", "today"}
    return frozenset(w[:6] for w in re.findall(r"[a-z]+", text.lower()) if w not in stop and len(w) > 2)


def routines(requests: list[tuple[float, str]], known: list[str], min_times: int = 3) -> list[dict[str, Any]]:
    """Requests the user made again and again (on different days), which could be saved as a workflow."""
    groups: list[dict[str, Any]] = []
    for at, text in sorted(requests):
        w = _words(text)
        if len(w) < 2:
            continue
        g = next((g for g in groups if len(w & g["words"]) / len(w | g["words"]) >= 0.6), None)
        if g is None:
            groups.append({"words": w, "texts": [text], "days": {datetime.fromtimestamp(at).date()}})
        else:
            g["texts"].append(text)
            g["days"].add(datetime.fromtimestamp(at).date())
    known_words = [_words(k) for k in known]
    out = []
    for g in groups:
        if len(g["texts"]) >= min_times and len(g["days"]) >= 2 and not any(len(g["words"] & k) >= 2 for k in known_words):
            out.append({"text": g["texts"][-1], "times": len(g["texts"]), "days": len(g["days"])})
    return sorted(out, key=lambda r: -r["times"])


def best_hours(activity_log: Path, days: int = 30, now: float | None = None) -> str:
    """When the user gets things done with Atlas, from the activity log (their own actions, not Atlas's)."""
    import time

    now = time.time() if now is None else now
    hours = [0] * 24
    mine = ("approval.allowed", "approval.denied", "tool.run", "mission.started", "settings.changed")
    try:
        lines = activity_log.read_text(encoding="utf-8", errors="replace").splitlines()[-20000:]
    except OSError:
        return ""
    for ln in lines:
        try:
            row = json.loads(ln)
        except ValueError:
            continue
        if row.get("action") in mine and now - row.get("at", 0) <= days * 86400:
            hours[datetime.fromtimestamp(row["at"]).hour] += 1
    total = sum(hours)
    if total < 20:
        return ""
    best = max(range(24), key=lambda h: hours[h] + hours[(h + 1) % 24])
    share = round(100 * (hours[best] + hours[(best + 1) % 24]) / total)
    return f"You get the most done with Atlas between {best:02d}:00 and {(best + 2) % 24:02d}:00 ({share}% of your activity)."


def suggestions(data: Path, todos: list[dict[str, Any]], calendar: Any, now: datetime | None = None, memory: Any = None,
                requests: list[tuple[float, str]] | None = None, workflows: list[str] | None = None) -> list[dict[str, str]]:
    now = now or datetime.now()
    today = now.date()
    out: list[dict[str, str]] = []

    # notes at the right time: what you told Atlas about the next event, an hour or two before it
    if memory is not None:
        soon = [e for e in calendar.between(now, now + timedelta(hours=3)) if not e.get("all_day")]
        for e in soon[:2]:
            notes = [m["fact"] for m in memory.relevant(" ".join([e["title"], e.get("location", ""), e.get("note", "")]), 3)]
            if notes:
                at = datetime.fromisoformat(e["start"]).strftime("%H:%M")
                out.append({"kind": "notes", "text": f"Before {e['title']} at {at}, you told Atlas: " + "; ".join(notes) + ".",
                            "ask": f"What do I need for {e['title']}?"})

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
    for g in latest.values():  # the deadline guardian: a goal due soon and not near done
        if g.get("done") or not g.get("by"):
            continue
        try:
            from .productivity import parse_when

            due = parse_when(str(g["by"]), now)
        except Exception:  # noqa: BLE001 - a deadline written in a way Atlas cannot read
            continue
        left = (due - now).total_seconds() / 86400
        if left < 0:
            out.append({"kind": "deadline", "text": f"\"{g['goal']}\" was due {g['by']} and is {g.get('progress', 0)}% done.",
                        "ask": f"Help me catch up on my goal: {g['goal']}."})
        elif left <= 3 and g.get("progress", 0) < 80:
            out.append({"kind": "deadline", "text": f"\"{g['goal']}\" is due in {max(1, round(left))} day(s) and is "
                        f"{g.get('progress', 0)}% done.", "ask": f"Make a plan to finish {g['goal']} by {g['by']}."})
    for g in latest.values():
        idle = (now.timestamp() - g.get("at", now.timestamp())) / 86400
        if not g.get("done") and idle >= 7 and not g.get("by"):
            out.append({"kind": "goal", "text": f"No progress noted on \"{g['goal']}\" for {int(idle)} days "
                        f"({g.get('progress', 0)}% done).", "ask": f"Let's look at my goal: {g['goal']}."})

    # the journal, if the user keeps one
    journal = _items(data / "journal.json")
    if journal:
        idle = (now.timestamp() - max(j.get("at", 0) for j in journal)) / 86400
        if idle >= 7:
            out.append({"kind": "journal", "text": f"Nothing in your journal for {int(idle)} days.",
                        "ask": "I'd like to write in my journal."})
    # routines worth automating: the same request again and again
    for r in routines(requests or [], workflows or [])[:2]:
        out.append({"kind": "routine", "text": f"You asked \"{r['text'][:80]}\" {r['times']} times on {r['days']} days. "
                    "Save it as a workflow to run it in one go?", "ask": f"Save this as a workflow: {r['text'][:200]}"})
    return out[:8]


def health_alert_shown(level: str) -> bool:
    """Computer-health alerts pop up unless Atlas is set to quiet (they are logged either way)."""
    return level != "quiet"
