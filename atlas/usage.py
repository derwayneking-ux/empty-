"""What the AI brains are used for, and the guards that keep that within what the user wants.

- Every AI answer is counted: per day and brain (calls, tokens in and out), and per task (a chat, or a mission).
- Rate limits: when a brain says it is over its limit (429), Atlas lets it rest for the time it asks (or a minute) and
  the backup brains answer meanwhile, instead of asking it again and again (free-tier guard).
- Daily limits the user sets: a number of requests a day for a brain (for example Groq's free tier), and a cap on the
  tokens a day the paid brains (Claude, OpenAI, OpenRouter) may use. When one is reached that brain is skipped until
  tomorrow and Atlas says why. A price per million tokens, if the user enters one, turns tokens into money.

Counts are Atlas's own (what each provider reported for each answer); the provider's bill is the final word.
"""

from __future__ import annotations

import json
import re
import threading
import time
from contextvars import ContextVar
from datetime import date
from pathlib import Path
from typing import Any, Callable

PAID = ("anthropic", "openai", "openrouter")
TASK: ContextVar[str] = ContextVar("atlas_task", default="chat")
KEEP_DAYS = 60
KEEP_TASKS = 200


class Usage:
    def __init__(self, path: Path, settings: Callable[[], Any], clock: Callable[[], float] = time.time):
        self.path, self.settings, self.clock = path, settings, clock
        self.resting: dict[str, float] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ store
    def _load(self) -> dict[str, Any]:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _today(self) -> str:
        return date.fromtimestamp(self.clock()).isoformat()

    def record(self, provider: str, model: str, tokens_in: int, tokens_out: int, task: str | None = None) -> None:
        from .config import write_private

        task = (task or TASK.get())[:120]
        with self._lock:
            d = self._load()
            days = d.setdefault("days", {})
            day = days.setdefault(self._today(), {})
            p = day.setdefault(provider, {"calls": 0, "in": 0, "out": 0})
            p["calls"] += 1
            p["in"] += max(0, int(tokens_in or 0))
            p["out"] += max(0, int(tokens_out or 0))
            for old in sorted(days)[:-KEEP_DAYS]:
                days.pop(old, None)
            tasks = d.setdefault("tasks", {})
            t = tasks.setdefault(task, {"calls": 0, "in": 0, "out": 0, "brains": []})
            t["calls"] += 1
            t["in"] += max(0, int(tokens_in or 0))
            t["out"] += max(0, int(tokens_out or 0))
            t["last"] = self.clock()
            if provider not in t["brains"]:
                t["brains"].append(provider)
            for old in sorted(tasks, key=lambda k: tasks[k].get("last", 0))[:-KEEP_TASKS]:
                tasks.pop(old, None)
            write_private(self.path, json.dumps(d, indent=1))

    def day(self, when: str | None = None) -> dict[str, dict[str, int]]:
        return self._load().get("days", {}).get(when or self._today(), {})

    def task(self, task: str) -> dict[str, Any]:
        return self._load().get("tasks", {}).get(task, {"calls": 0, "in": 0, "out": 0, "brains": []})

    # ------------------------------------------------------------------ money
    def price(self, provider: str) -> float:
        prices = getattr(self.settings(), "prices", {}) or {}
        try:
            return max(0.0, float(prices.get(provider, 0) or 0))
        except (TypeError, ValueError):
            return 0.0

    def cost(self, provider: str, tokens: int) -> float | None:
        p = self.price(provider)
        return round(tokens * p / 1_000_000, 4) if p else None

    # ------------------------------------------------------------------ guards
    def rest(self, provider: str, error: str) -> None:
        """A brain said it is over its limit: let it rest for as long as it asked (or a minute)."""
        e = error.lower()
        if not any(w in e for w in ("429", "rate limit", "rate-limit", "rate_limit", "too many requests", "quota")):
            return
        secs = 60.0
        m = re.search(r"(?:try again in|retry after|retry-after:?)\s*(?:(\d+)h)?\s*(?:(\d+)m(?!s))?\s*(?:([\d.]+)\s*s)?", e)
        if m and any(m.groups()):
            secs = int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3) or 0)
        self.resting[provider] = self.clock() + min(max(secs, 5.0), 6 * 3600)

    def blocked(self, provider: str) -> str:
        """Why this brain may not be asked now, or "" if it may."""
        until = self.resting.get(provider, 0)
        if until > self.clock():
            return (f"it is resting after a rate limit (429) until "
                    f"{time.strftime('%H:%M:%S', time.localtime(until))}")
        s = self.settings()
        today = self.day()
        limits = getattr(s, "daily_limits", {}) or {}
        try:
            limit = int(limits.get(provider, 0) or 0)
        except (TypeError, ValueError):
            limit = 0
        if limit and today.get(provider, {}).get("calls", 0) >= limit:
            return f"it reached the daily limit you set ({limit} requests a day)"
        cap = int(getattr(s, "daily_token_cap", 0) or 0)
        if cap and provider in PAID:
            used = sum(v["in"] + v["out"] for k, v in today.items() if k in PAID)
            if used >= cap:
                return f"your daily spending cap for paid brains is reached ({used:,} of {cap:,} tokens today)"
        return ""

    # ------------------------------------------------------------------ report
    def report(self) -> dict[str, Any]:
        from .config import PROVIDERS

        d = self._load()
        today = self.day()
        brains = []
        for p, v in sorted(today.items()):
            tokens = v["in"] + v["out"]
            brains.append({"provider": p, "label": PROVIDERS.get(p, {}).get("label", p), "calls": v["calls"],
                           "tokens_in": v["in"], "tokens_out": v["out"], "cost": self.cost(p, tokens),
                           "blocked": self.blocked(p)})
        week = {}
        for day_, per in sorted(d.get("days", {}).items())[-7:]:
            week[day_] = {"calls": sum(v["calls"] for v in per.values()),
                          "tokens": sum(v["in"] + v["out"] for v in per.values())}
        tasks = sorted(d.get("tasks", {}).items(), key=lambda kv: -kv[1].get("last", 0))[:20]
        s = self.settings()
        return {"today": brains, "week": week,
                "tasks": [{"task": k, "calls": v["calls"], "tokens": v["in"] + v["out"], "brains": v["brains"],
                           "last": v.get("last", 0)} for k, v in tasks],
                "daily_token_cap": int(getattr(s, "daily_token_cap", 0) or 0),
                "paid_tokens_today": sum(v["in"] + v["out"] for k, v in today.items() if k in PAID),
                "resting": {p: t for p, t in self.resting.items() if t > self.clock()}}


def install(usage: Usage) -> None:
    """Make every AI call go through the guards and be counted."""
    from . import llm

    def before(provider: str) -> None:
        why = usage.blocked(provider)
        if why:
            raise llm.LLMError(f"Atlas did not ask this brain: {why}.")

    def after(provider: str, model: str, reply: Any) -> None:
        usage.record(provider, model, getattr(reply, "tokens_in", 0), getattr(reply, "tokens_out", 0))

    def failed(provider: str, error: str) -> None:
        usage.rest(provider, error)

    llm.HOOKS.update(before=before, after=after, failed=failed)
