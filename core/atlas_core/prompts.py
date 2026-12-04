"""The Prompt Library: example requests, grouped, with [placeholders] to fill in.

The idea (categories, placeholders, search and favourites) comes from open-jarvis's Android prompt library (MIT,
tokenarc/open-jarvis). These prompts are Atlas's own and only ask for things Atlas can do.
"""

from __future__ import annotations

import re
from typing import Any

LIBRARY: list[dict[str, Any]] = [
    {"category": "Everyday", "prompts": [
        "What's the weather in [city] tomorrow?",
        "Set a timer for [minutes] minutes",
        "Add [items] to my shopping list",
        "Remind me to [task] at [time]",
        "Convert [amount] USD to TTD",
        "Play some [genre] music",
    ]},
    {"category": "Plan my day", "prompts": [
        "What's on my calendar today, and am I free at [time]?",
        "Add [event] to my calendar on [date] at [time]",
        "Catch me up on what I missed while I was away",
        "Give me today's news headlines about [topic]",
        "Run my good morning routine",
    ]},
    {"category": "Files and notes", "prompts": [
        "Find the PDF about [subject] in my documents",
        "Tidy up my Downloads folder",
        "Compare [file one] and [file two] and tell me what changed",
        "Remember that [fact]",
        "Search my notes for [topic], with the file and page",
    ]},
    {"category": "Research and money", "prompts": [
        "Research [question] and cite your sources",
        "Get a second opinion on this plan: [plan]",
        "How is [stock or crypto] doing today?",
        "I spent [amount] on [category]",
        "Find the cheapest flight from [city] to [city] on [date]",
        "Watch the price of [product page link] and tell me when it drops",
    ]},
    {"category": "Work smarter (skill packs)", "prompts": [
        "Help me brainstorm [idea] before we decide anything",
        "Debug this step by step, root cause first: [problem]",
        "Write an implementation plan for [feature]",
        "Review this code for bugs before I merge it: [paste or file]",
        "Use test-driven development to add [feature] to [project]",
    ]},
    {"category": "Talk style", "prompts": [
        "Talk terse from now on",
        "Caveman ultra mode",
        "Back to normal replies, please",
    ]},
    {"category": "Game development", "prompts": [
        "Which game engine should I use for a [2D or 3D] [genre] game on [platform]?",
        "Find free [pixel art editor, sound effect tool, level editor] tools",
        "Plan a 48-hour game jam game about [theme] for [team size] people",
        "What should I learn for [multiplayer servers, rendering, game AI]? Show me the tech map",
        "How do I export a rigged character from Blender to Unreal?",
        "Explain the modules of Ellan Jiang's Unity Game Framework",
    ]},
    {"category": "Unreal Editor", "prompts": [
        "Is Unreal connected?",
        "List the actors in my level",
        "Spawn a point light called [name] 300 units above the origin",
        "Make a Blueprint [name] with a cube mesh that simulates physics",
        "What does the event graph of [Blueprint] do?",
    ]},
    {"category": "Minecraft", "prompts": [
        "How do I get a [diamond pickaxe]? I have [inventory]",
        "Plan [16 torches] from scratch",
        "What do I need for an enchanting table?",
        "That plan for [item] worked: remember it",
    ]},
]

_PLACEHOLDER = re.compile(r"\[([^\]]+)\]")


def placeholders(text: str) -> list[str]:
    return _PLACEHOLDER.findall(text)


def library(query: str = "") -> list[dict[str, Any]]:
    """Categories with their prompts; a query keeps prompts (and categories) containing every word."""
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if w]
    out = []
    for cat in LIBRARY:
        rows = [{"text": p, "placeholders": placeholders(p)} for p in cat["prompts"]
                if not words or all(w in f"{cat['category']} {p}".lower() for w in words)]
        if rows:
            out.append({"category": cat["category"], "prompts": rows})
    return out
