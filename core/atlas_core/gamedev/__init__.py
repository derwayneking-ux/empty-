"""Game development helpers: a tool finder, a technology map, learn guides, a crafting planner and Unreal bridges.

Combined into Atlas from awesome-GameDev-tool and awesome-game-development-tools (CC0), GameDevMind-EN (MIT),
the two GameFramework projects, the SFML Game Development book, JARVIS-1's planning approach, unreal-engine-mcp and
EngineWire (MIT). third_party/sources.json records where each part came from.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..security import Risk
from ..tools import Tool, ToolError, ToolResult, _obj
from . import catalog, craft, learn
from .unreal import build_unreal_tools

TAGS = ["OSS", "FREE", "FREEMIUM", "PAID", "WEB", "AI"]


def build_gamedev_tools(data_dir: Path) -> dict[str, Tool]:
    memory = craft.PlanMemory(Path(data_dir) / "craft_plans.json")

    async def tools(a: dict[str, Any]) -> ToolResult:
        hits = catalog.search_tools(str(a.get("query") or ""), str(a.get("category") or ""),
                                    [str(t) for t in a.get("tags") or []], int(a.get("limit") or 12))
        if not hits:
            cats = ", ".join(c["name"] for c in catalog.categories()[:24])
            return ToolResult(True, f"No tools matched. Categories: {cats}.", {"tools": []})
        text = f"{len(hits)} game-dev tools (from two CC0 lists):\n" + "\n".join(catalog.format_tool(t) for t in hits)
        return ToolResult(True, text, {"tools": hits})

    async def techmap(a: dict[str, Any]) -> ToolResult:
        topic = str(a.get("topic") or "").strip()
        depth = max(1, min(int(a.get("depth") or (2 if not topic else 3)), 5))
        found = catalog.find_topic(topic)
        if found is None:
            top = ", ".join(catalog._clean(c["title"]) for c in catalog.load_map()["root"].get("children", []))
            return ToolResult(True, f"No topic matched {topic!r}. The map's main areas: {top}.", {})
        node, path = found
        where = " > ".join(catalog._clean(p) or p for p in path)
        text = f"{where}\n{catalog.render_topic(node, depth)}\n(GameDevMind by Gong Lei, MIT)"
        return ToolResult(True, text, {"path": path})

    async def guides(a: dict[str, Any]) -> ToolResult:
        topic = str(a.get("topic") or "").strip()
        if not topic:
            rows = [f"- {g['id']}: {g['title']}" for g in learn.GUIDES]
            return ToolResult(True, "Guides (give one as topic):\n" + "\n".join(rows), {"guides": learn.index()})
        g = learn.find_guide(topic)
        if g is None:
            raise ToolError(f"No guide about {topic!r}. Guides: {', '.join(x['id'] for x in learn.GUIDES)}.")
        return ToolResult(True, learn.render(g), {"guide": g["id"]})

    async def plan(a: dict[str, Any]) -> ToolResult:
        try:
            p = craft.plan(a.get("goal") or "", a.get("inventory") or "", str(a.get("fuel") or ""))
        except craft.PlanError as exc:
            return ToolResult(False, str(exc), {})
        text = p.text()
        past = memory.recall(p.goal)
        if past:
            text += "\nLast times: " + "; ".join(
                ("worked" if r["success"] else "failed") + (f" ({r['note']})" if r.get("note") else "") for r in past)
        return ToolResult(True, text, {**p.to_json(), "memory": past})

    async def result(a: dict[str, Any]) -> ToolResult:
        try:
            goal = craft.parse_items(a.get("goal") or "")
        except craft.PlanError as exc:
            return ToolResult(False, str(exc), {})
        if not goal:
            raise ToolError("Say which goal this was, as given to craft_plan.")
        entry = memory.record(goal, bool(a.get("success")), str(a.get("note") or ""))
        what = ", ".join(craft.say(n, k) for k, n in goal.items())
        return ToolResult(True, f"Noted: the plan for {what} {'worked' if entry['success'] else 'did not work'}.", entry)

    s = {"type": "string"}
    out = {
        "gamedev_tools": Tool("gamedev_tools", "Find game-development tools (engines, art, audio, level editors, "
                              "networking, AI and more; 1,039 entries) by need, category and tags: OSS (open source), "
                              "FREE, FREEMIUM, PAID, WEB (in the browser), AI.",
                              _obj({"query": s, "category": s, "tags": {"type": "array", "items": {"type": "string", "enum": TAGS}},
                                    "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, []),
                              lambda a: Risk.READ, tools, "gamedev"),
        "gamedev_map": Tool("gamedev_map", "Browse the game-development technology map (client, server, engine, graphics, "
                            "tools, production): give a topic to see what it covers and what to learn.",
                            _obj({"topic": s, "depth": {"type": "integer", "minimum": 1, "maximum": 5}}, []),
                            lambda a: Risk.READ, techmap, "gamedev"),
        "gamedev_learn": Tool("gamedev_learn", "Set-up and learning guides: the Unreal bridges (EngineWire, UnrealMCP), "
                              "Blender to Unreal export, the Unity GameFrameworks, the SFML game book, the tech map and "
                              "the tool finder. No topic lists them.", _obj({"topic": s}, []),
                              lambda a: Risk.READ, guides, "gamedev"),
        "craft_plan": Tool("craft_plan", "Plan how to get a Minecraft item (Java Edition recipes): ordered mine, craft and "
                           "smelt steps from what the user already has, with the tools and stations each step needs.",
                           _obj({"goal": s, "inventory": s, "fuel": {"type": "string", "enum": ["coal", "charcoal", "planks", "log"]}},
                                ["goal"]), lambda a: Risk.READ, plan, "gamedev"),
        "craft_plan_result": Tool("craft_plan_result", "Remember whether a crafting plan worked, so later plans for the "
                                  "same goal mention it.", _obj({"goal": s, "success": {"type": "boolean"}, "note": s},
                                                                ["goal", "success"]), lambda a: Risk.PERSONAL, result, "gamedev"),
    }
    return out


__all__ = ["build_gamedev_tools", "build_unreal_tools", "catalog", "craft", "learn"]
