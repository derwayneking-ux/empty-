"""API routes for the parts combined into Atlas from other projects: skill packs, MCP servers, game-dev helpers, the
Unreal bridges and the Prompt Library. PC-only, except the read-only Prompt Library (GET /api/prompts), which is on the
paired-phone allow list in phonelink.py."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from . import prompts
from .gamedev import catalog, craft, learn, unreal
from .mcp import PRESETS, McpError, preset_config
from .skills import PACKS
from .tools import ToolError


class McpServerBody(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,40}$")
    config: dict[str, Any]


class McpEnabledBody(BaseModel):
    enabled: bool


class McpPresetBody(BaseModel):
    name: str = Field("", pattern=r"^[A-Za-z0-9_.-]{0,40}$")
    values: dict[str, str] = Field(default_factory=dict)


class McpImportBody(BaseModel):
    text: str = Field(min_length=1, max_length=100_000)


class CraftBody(BaseModel):
    goal: str = Field(min_length=1, max_length=500)
    inventory: str = Field(default="", max_length=4000)
    fuel: str = Field(default="", pattern=r"^(|coal|charcoal|planks|log)$")


class CraftResultBody(BaseModel):
    goal: str = Field(min_length=1, max_length=500)
    success: bool
    note: str = Field(default="", max_length=500)


def add_routes(app: FastAPI, engine: Any, settings: Any, audit: Any, bad: Callable[[Exception, int], HTTPException]) -> None:
    from pathlib import Path

    memory = craft.PlanMemory(Path(settings.data_dir) / "craft_plans.json")

    # ---------------------------------------------------------------- skill packs
    # /api/skills is the routines-as-skills list (api.py); skill packs are instruction packs, so they live apart.
    @app.get("/api/skillpacks")
    async def skillpacks_list() -> dict[str, Any]:
        lib = engine.skills
        found = lib.all()
        return {"skills": [s.summary() for s in found.values()], "packs": PACKS,
                "user_dir": str(lib.user_dir) if lib.user_dir else None, "problems": lib.problems}

    @app.get("/api/skillpacks/{name}")
    async def skillpack_get(name: str) -> dict[str, Any]:
        try:
            s = engine.skills.get(name)
        except ToolError as exc:
            raise HTTPException(404, str(exc))
        return s.summary() | {"body": s.body}

    # ---------------------------------------------------------------- MCP servers
    def servers_view() -> list[dict[str, Any]]:
        reg = engine.mcp
        try:
            found = reg.servers()
        except McpError as exc:
            raise bad(exc, 500)
        return [s.public() | {"last_error": reg.last_error.get(n)} for n, s in found.items()]

    @app.get("/api/mcp/servers")
    async def mcp_list() -> dict[str, Any]:
        return {"servers": servers_view(), "file": str(engine.mcp.path)}

    @app.post("/api/mcp/servers")
    async def mcp_save(body: McpServerBody) -> dict[str, Any]:
        try:
            cfg = engine.mcp.upsert(body.name, body.config)
        except McpError as exc:
            raise bad(exc, 400)
        audit.record("user", "mcp.server_saved", {"name": cfg.name, "transport": cfg.transport})
        return {"servers": servers_view(), "file": str(engine.mcp.path)}

    @app.delete("/api/mcp/servers/{name}")
    async def mcp_remove(name: str) -> dict[str, Any]:
        if not engine.mcp.remove(name):
            raise HTTPException(404, "No such server")
        audit.record("user", "mcp.server_removed", {"name": name})
        return {"servers": servers_view(), "file": str(engine.mcp.path)}

    @app.post("/api/mcp/servers/{name}/check")
    async def mcp_check(name: str) -> dict[str, Any]:
        """The user pressed Check: connect (starting a local server if it is one) and list the tools Atlas may use."""
        try:
            tools, hidden = await engine.mcp.visible_tools(name, fresh=True)
        except ToolError as exc:
            raise bad(engine.mcp.last_error.get(name) or exc, 502)
        audit.record("user", "mcp.server_checked", {"name": name, "tools": len(tools)})
        return {"name": name, "hidden": hidden,
                "tools": [{"name": t.get("name"), "description": str(t.get("description") or "")[:300]} for t in tools]}

    @app.post("/api/mcp/servers/{name}/doctor")
    async def mcp_doctor(name: str, probe: bool = False) -> dict[str, Any]:
        """Like `openclaw mcp doctor NAME [--probe]`: check the settings; with probe, connect and list the tools."""
        try:
            report = await engine.mcp.doctor(name, probe=probe)
        except ToolError as exc:
            raise HTTPException(404, str(exc))
        except McpError as exc:
            raise bad(exc, 500)
        audit.record("user", "mcp.server_doctor", {"name": name, "probe": probe, "ok": report["ok"]})
        return report

    @app.post("/api/mcp/servers/{name}/enabled")
    async def mcp_enabled(name: str, body: McpEnabledBody) -> dict[str, Any]:
        try:
            engine.mcp.set_enabled(name, body.enabled)
        except ToolError as exc:
            raise HTTPException(404, str(exc))
        audit.record("user", "mcp.server_enabled" if body.enabled else "mcp.server_disabled", {"name": name})
        return {"servers": servers_view(), "file": str(engine.mcp.path)}

    @app.get("/api/mcp/presets")
    async def mcp_presets() -> list[dict[str, Any]]:
        return [{"id": k, "name": v["name"], "about": v["about"], "fields": v["fields"]} for k, v in PRESETS.items()]

    @app.post("/api/mcp/presets/{preset}")
    async def mcp_add_preset(preset: str, body: McpPresetBody) -> dict[str, Any]:
        try:
            cfg = engine.mcp.upsert(body.name or preset, preset_config(preset, body.values))
        except McpError as exc:
            raise bad(exc, 400)
        audit.record("user", "mcp.server_saved", {"name": cfg.name, "transport": cfg.transport, "preset": preset})
        return {"servers": servers_view(), "file": str(engine.mcp.path)}

    @app.post("/api/mcp/import")
    async def mcp_import(body: McpImportBody) -> dict[str, Any]:
        """Pasted from a README or another app (Claude Desktop, OpenClaw, VS Code): a config or `mcp add` lines."""
        try:
            added = engine.mcp.import_text(body.text)
        except McpError as exc:
            raise bad(exc, 400)
        audit.record("user", "mcp.servers_imported", {"names": added})
        return {"added": added, "servers": servers_view(), "file": str(engine.mcp.path)}

    # ---------------------------------------------------------------- game development
    @app.get("/api/gamedev/tools")
    async def gd_tools(q: str = Query("", max_length=200), category: str = Query("", max_length=100),
                       tag: list[str] = Query(default=[]), limit: int = Query(30, ge=1, le=100)) -> dict[str, Any]:
        hits = catalog.search_tools(q, category, tag, limit)
        return {"tools": hits, "count": len(hits), "tags": catalog.load_tools()["tags"], "sources": catalog.load_tools()["sources"]}

    @app.get("/api/gamedev/categories")
    async def gd_categories() -> list[dict[str, Any]]:
        return catalog.categories()

    @app.get("/api/gamedev/techmap")
    async def gd_map(topic: str = Query("", max_length=200), depth: int = Query(2, ge=1, le=6)) -> dict[str, Any]:
        found = catalog.find_topic(topic) if topic else (catalog.load_map()["root"], [catalog.load_map()["root"]["title"]])
        if found is None:
            raise HTTPException(404, f"No topic matched {topic!r}")
        node, path = found
        m = catalog.load_map()
        return {"path": [catalog._clean(p) or p for p in path], "node": catalog.map_outline(node, depth),
                "source": m["source"], "license": m["license"], "topics": m["topics"]}

    @app.get("/api/gamedev/learn")
    async def gd_learn() -> list[dict[str, Any]]:
        return [learn.public(g) for g in learn.GUIDES]

    @app.post("/api/gamedev/craftplan")
    async def gd_craft(body: CraftBody) -> dict[str, Any]:
        try:
            p = craft.plan(body.goal, body.inventory, body.fuel)
        except craft.PlanError as exc:
            raise bad(exc, 400)
        return p.to_json() | {"text": p.text(), "memory": memory.recall(p.goal)}

    @app.post("/api/gamedev/craftplan/result")
    async def gd_craft_result(body: CraftResultBody) -> dict[str, Any]:
        try:
            goal = craft.parse_items(body.goal)
        except craft.PlanError as exc:
            raise bad(exc, 400)
        return memory.record(goal, body.success, body.note)

    @app.get("/api/gamedev/unreal/status")
    async def gd_unreal() -> dict[str, Any]:
        return await unreal.probe(settings)

    # ---------------------------------------------------------------- prompt library
    @app.get("/api/prompts")
    async def prompt_library(q: str = Query("", max_length=200)) -> list[dict[str, Any]]:
        return prompts.library(q)
