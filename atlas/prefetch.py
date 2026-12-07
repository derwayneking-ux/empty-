"""Starting likely lookups early: when a message plainly asks for the weather or an exchange rate, Atlas starts that
lookup while the AI is still reading the message, so the answer is ready (in Atlas's ten-minute copy) when the AI
asks for it.

Only for the lookups you already let run without asking (Settings, trusted lookups), never in offline mode: a
lookup you have to approve is never started before you approve it. A guess that turns out wrong costs nothing but
one public lookup you had allowed anyway.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, Awaitable, Callable

WEATHER = re.compile(r"\b(weather|forecast|rain(?:ing|y)?|temperature|umbrella|sunny|storm|hurricane|how hot|how cold)\b",
                     re.I)
PLACE = re.compile(r"\b(?:in|for|at|over)\s+((?:[A-Z][\w'.-]*|of|de|la|del|du|St\.?)(?:[ ,]+(?:[A-Z][\w'.-]*|of|de|la|del|du))*)")
MONEY = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*([A-Za-z]{3})\s+(?:to|in|into|=|as)\s+([A-Za-z]{3})\b")
DAYS = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Today", "Tomorrow", "The"}

_running: set[asyncio.Task] = set()  # kept so a lookup is not dropped half-way


def guess(text: str, home_place: str, trusted: list[str] | set[str]) -> list[tuple[str, dict[str, Any]]]:
    """The lookups this message is plainly about, with their arguments, among the trusted ones."""
    out: list[tuple[str, dict[str, Any]]] = []
    if "weather" in trusted and WEATHER.search(text):
        m = PLACE.search(text)
        place = m.group(1).strip(" ,") if m and m.group(1).split()[0] not in DAYS else home_place
        if place:
            out.append(("weather", {"place": place}))
    if "currency_convert" in trusted:
        m = MONEY.search(text)
        if m and m.group(2).lower() != m.group(3).lower():
            out.append(("currency_convert", {"amount": float(m.group(1).replace(",", "")),
                                            "from": m.group(2).upper(), "to": m.group(3).upper()}))
    return out


def start(text: str, settings: Any, run: Callable[[str, dict[str, Any]], Awaitable[Any]]) -> list[str]:
    """Start the likely lookups in the background; returns their names. Failures are ignored here (the real call
    reports them)."""
    if getattr(settings, "offline", False):
        return []
    started = []
    for name, args in guess(text, getattr(settings, "home_place", "") or "", settings.trusted_lookups or []):
        async def go(name=name, args=args):
            try:
                await run(name, args)
            except Exception:  # noqa: BLE001 - an early guess that fails changes nothing
                pass
        t = asyncio.get_running_loop().create_task(go())
        _running.add(t)
        t.add_done_callback(_running.discard)
        started.append(name)
    return started


async def lookup(name: str, args: dict[str, Any]) -> Any:
    """The same lookup the tool does, so its answer lands in the same ten-minute copy."""
    from . import sources

    if name == "weather":
        return await sources.weather(args["place"])
    if name == "currency_convert":
        return await sources.convert(args["amount"], args["from"], args["to"])
    raise KeyError(name)
