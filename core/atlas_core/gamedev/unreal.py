"""Atlas's bridges to an open Unreal Editor.

Two editor plugins, two ways in:

- UnrealMCP, from flopperam/unreal-engine-mcp (MIT). The plugin listens on 127.0.0.1:55557 and takes one JSON command
  per message: {"type": "<command>", "params": {...}}. It answers {"status": "success", "result": {...}} or
  {"status": "error", "error": "..."}. It reads each message in a single 8 KB read and serves one client at a time,
  so Atlas sends one small command per connection. Atlas speaks this itself; the project's Python server is not used.
- EngineWire, from ChiR24/Unreal_mcp (MIT). The plugin serves MCP over HTTP at http://127.0.0.1:3000/mcp with one
  tool, "unreal", whose operations are search, describe and execute. Requests carry the per-project capability token
  from <Project>/Saved/MCP/capability-token in the X-MCP-Capability-Token header. When the editor writes
  Saved/MCP/endpoint.json (pid, port, state), Atlas uses that port, and sends the token only while the process that
  wrote the file is still running, so a port taken over by another program never receives it.

What the editor sends back (actor names, Blueprint text) is handed to the model as untrusted content.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..mcp import HttpSession, McpError, _is_loopback, tool_result_text
from ..security import Risk, wrap_untrusted
from ..tools import Tool, ToolError, ToolResult, _obj

DEFAULT_MCP_URL = "http://127.0.0.1:3000/mcp"
DEFAULT_TCP_PORT = 55557
MAX_COMMAND_BYTES = 8000  # the plugin reads one 8 KB buffer per message
MAX_REPLY_BYTES = 20 * 1024 * 1024
MAX_TEXT = 30000


class UnrealError(Exception):
    pass


# --------------------------------------------------------------------------- UnrealMCP (TCP 55557)

V3 = "[x, y, z]"
# name: (risk, what it does, parameters). Parameter names are the plugin's own (UnrealMCP C++ source).
COMMANDS: dict[str, tuple[Risk, str, str]] = {
    "ping": (Risk.READ, "Check the plugin answers.", "none"),
    "get_actors_in_level": (Risk.READ, "List every actor in the open level with its class and transform.", "none"),
    "find_actors_by_name": (Risk.READ, "Find actors whose name matches a pattern.", "pattern"),
    "get_actor_material_info": (Risk.READ, "The materials on an actor's mesh slots.", "actor_name"),
    "get_available_materials": (Risk.READ, "List materials in the project.",
                                "search_path (optional, e.g. /Game/Materials), include_engine_materials (bool)"),
    "get_blueprint_material_info": (Risk.READ, "The materials on a Blueprint component.", "blueprint_name, component_name"),
    "read_blueprint_content": (Risk.READ, "Read a Blueprint: components, variables, functions, event graph, interfaces.",
                               "blueprint_path, include_components, include_variables, include_functions, "
                               "include_event_graph, include_interfaces (bools, optional)"),
    "analyze_blueprint_graph": (Risk.READ, "Nodes, pin connections and execution flow of one Blueprint graph.",
                                "blueprint_path, graph_name (default EventGraph), include_node_details, "
                                "include_pin_connections, trace_execution_flow (bools)"),
    "get_blueprint_variable_details": (Risk.READ, "Details of a Blueprint's variables (or one of them).",
                                       "blueprint_path, variable_name (optional)"),
    "get_blueprint_function_details": (Risk.READ, "Details of a Blueprint's functions (or one of them).",
                                       "blueprint_path, function_name (optional), include_graph (bool)"),
    "spawn_actor": (Risk.CONTROL, "Place an actor in the level.",
                    f"name, type (StaticMeshActor, PointLight, SpotLight, DirectionalLight or CameraActor), "
                    f"location {V3}, rotation [pitch, yaw, roll], scale {V3}, static_mesh (path, for StaticMeshActor)"),
    "set_actor_transform": (Risk.CONTROL, "Move, rotate or scale an actor.", f"name, location {V3}, rotation, scale (each optional)"),
    "spawn_blueprint_actor": (Risk.CONTROL, "Place an instance of a Blueprint in the level.",
                              f"blueprint_name, actor_name, location {V3}, rotation"),
    "create_blueprint": (Risk.CONTROL, "Create a Blueprint class.", "name, parent_class (e.g. Actor, Pawn)"),
    "add_component_to_blueprint": (Risk.CONTROL, "Add a component to a Blueprint.",
                                   f"blueprint_name, component_type (e.g. StaticMeshComponent, PointLightComponent), "
                                   f"component_name, location {V3}, rotation, scale"),
    "set_static_mesh_properties": (Risk.CONTROL, "Set a mesh component's mesh (and material).",
                                   "blueprint_name, component_name, static_mesh (e.g. /Engine/BasicShapes/Cube.Cube), material"),
    "set_physics_properties": (Risk.CONTROL, "Physics on a Blueprint component.",
                               "blueprint_name, component_name, simulate_physics (bool), mass, linear_damping, angular_damping"),
    "compile_blueprint": (Risk.CONTROL, "Compile a Blueprint after changes.", "blueprint_name"),
    "apply_material_to_actor": (Risk.CONTROL, "Put a material on an actor.", "actor_name, material_path, material_slot (default 0)"),
    "apply_material_to_blueprint": (Risk.CONTROL, "Put a material on a Blueprint component.",
                                    "blueprint_name, component_name, material_path, material_slot"),
    "set_mesh_material_color": (Risk.CONTROL, "Tint a component's material.",
                                "blueprint_name, component_name, color [r, g, b, a] (0 to 1), material_path, "
                                "parameter_name (default BaseColor), material_slot"),
    "add_blueprint_node": (Risk.CONTROL, "Add a node to a Blueprint graph.",
                           "blueprint_name, node_type (Branch, Comparison, Switch, SwitchEnum, SwitchInteger, "
                           "ExecutionSequence, VariableGet, VariableSet, MakeArray, Print, CallFunction, Select, "
                           "SpawnActor, DynamicCast, ClassDynamicCast, CastByteToEnum, Timeline, GetDataTableRow, "
                           "AddComponentByClass, Self, ConstructObject, Knot, Event), node_params {pos_x, pos_y, "
                           "message, variable_name, target_function, event_type, ...}, function_name (graph, optional)"),
    "connect_nodes": (Risk.CONTROL, "Wire two pins together.",
                      "blueprint_name, source_node_id, source_pin_name, target_node_id, target_pin_name, function_name (optional)"),
    "add_event_node": (Risk.CONTROL, "Add an event (e.g. ReceiveBeginPlay, ReceiveTick).", "blueprint_name, event_name, pos_x, pos_y"),
    "set_node_property": (Risk.CONTROL, "Change a node's property or pins.",
                          "blueprint_name, node_id, property_name, property_value, action (optional), function_name"),
    "create_variable": (Risk.CONTROL, "Add a variable to a Blueprint.",
                        "blueprint_name, variable_name, variable_type (bool, int, float, string, vector, ...), "
                        "default_value, is_public, tooltip, category"),
    "set_blueprint_variable_properties": (Risk.CONTROL, "Change a variable's settings.",
                                          "blueprint_name, variable_name, and any of: var_name, var_type, is_public, "
                                          "is_editable_in_instance, tooltip, category, default_value, expose_on_spawn, "
                                          "replication_enabled, slider_range_min, slider_range_max"),
    "create_function": (Risk.CONTROL, "Add a function to a Blueprint.", "blueprint_name, function_name, return_type (optional)"),
    "add_function_input": (Risk.CONTROL, "Add an input to a function.", "blueprint_name, function_name, param_name, param_type, is_array"),
    "add_function_output": (Risk.CONTROL, "Add an output to a function.", "blueprint_name, function_name, param_name, param_type, is_array"),
    "rename_function": (Risk.CONTROL, "Rename a function.", "blueprint_name, old_function_name, new_function_name"),
    "delete_actor": (Risk.DESTRUCTIVE, "Delete an actor from the level.", "name"),
    "delete_node": (Risk.DESTRUCTIVE, "Delete a node from a Blueprint graph.", "blueprint_name, node_id, function_name (optional)"),
    "delete_function": (Risk.DESTRUCTIVE, "Delete a function from a Blueprint.", "blueprint_name, function_name"),
}


class UnrealTcp:
    """One command per connection to the UnrealMCP plugin."""

    def __init__(self, host: str = "127.0.0.1", port: int = DEFAULT_TCP_PORT, timeout: float = 60.0, connect_timeout: float = 3.0):
        self.host, self.port, self.timeout, self.connect_timeout = host, int(port), timeout, connect_timeout

    async def send(self, command: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        body = json.dumps({"type": command, "params": params or {}}, ensure_ascii=False).encode("utf-8")
        if len(body) > MAX_COMMAND_BYTES:
            raise UnrealError(f"that command is {len(body)} bytes; the UnrealMCP plugin reads at most {MAX_COMMAND_BYTES} "
                              "bytes at a time, so split it into smaller steps")
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), self.connect_timeout)
        except (OSError, asyncio.TimeoutError) as exc:
            raise UnrealError(f"nothing answers on {self.host}:{self.port}. Open the project in the Unreal Editor with "
                              "the UnrealMCP plugin enabled") from exc
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.timeout
        buf = b""
        msg: Any = None
        try:
            writer.write(body)
            await writer.drain()
            while True:
                left = deadline - loop.time()
                if left <= 0:
                    raise UnrealError(f"the editor did not finish answering {command} in {self.timeout:.0f} seconds")
                try:
                    chunk = await asyncio.wait_for(reader.read(65536), left)
                except asyncio.TimeoutError:
                    continue  # the deadline check above reports it
                if not chunk:
                    break
                buf += chunk
                if len(buf) > MAX_REPLY_BYTES:
                    raise UnrealError("the editor's answer was too large")
                try:
                    msg = json.loads(buf.decode("utf-8"))
                    break
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue  # not all of it yet
        except (ConnectionError, OSError) as exc:
            raise UnrealError(f"the connection to the editor broke: {exc}") from exc
        finally:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), 2.0)
            except (OSError, asyncio.TimeoutError, ConnectionError):
                pass
        if msg is None:
            raise UnrealError("the editor closed the connection without a complete answer" if buf else
                              "the editor closed the connection without answering")
        if not isinstance(msg, dict):
            raise UnrealError("the editor's answer was not a JSON object")
        if msg.get("status") == "error" or msg.get("success") is False:
            raise UnrealError(str(msg.get("error") or msg.get("message") or "the editor reported an error"))
        if msg.get("status") == "success":
            res = msg.get("result")
            return res if isinstance(res, dict) else {"result": res}
        return msg


# --------------------------------------------------------------------------- EngineWire (MCP over HTTP)


@dataclass
class Target:
    url: str          # "" when Atlas must not connect (the editor that wrote endpoint.json is gone)
    token: str
    note: str = ""    # why there is no token or URL, for the user


def project_root(project: str) -> Path | None:
    raw = (project or "").strip().strip('"')
    if not raw:
        return None
    p = Path(os.path.expandvars(os.path.expanduser(raw)))
    return p.parent if p.suffix.lower() == ".uproject" else p


def _pid_alive(pid: int) -> bool:
    try:
        import psutil

        return psutil.pid_exists(pid)
    except Exception:  # psutil missing or refused: assume it runs, as the port check still follows
        return True


def read_endpoint(root: Path) -> dict[str, Any] | None:
    """Saved/MCP/endpoint.json when it has the shape EngineWire writes."""
    try:
        raw = json.loads((root / "Saved" / "MCP" / "endpoint.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    pid, port, state = raw.get("pid"), raw.get("port"), raw.get("state")
    if not (isinstance(pid, int) and pid > 0 and isinstance(port, int) and 0 < port < 65536):
        return None
    if state not in ("listening", "closed_cleanly"):
        return None
    return {"pid": pid, "port": port, "state": state, "pluginVersion": raw.get("pluginVersion")}


def enginewire_target(project: str, url: str = DEFAULT_MCP_URL) -> Target:
    """Where EngineWire listens for this project, and its capability token. A URL other than the default turns
    endpoint.json discovery off, as in EngineWire's own proxy."""
    root = project_root(project)
    explicit = url if url and url.rstrip("/") != DEFAULT_MCP_URL else ""
    target_url = explicit or DEFAULT_MCP_URL
    token, note = "", ""
    if root is None:
        note = "no Unreal project folder is set, so Atlas has no capability token; set it in GameDev > Unreal"
    else:
        tf = root / "Saved" / "MCP" / "capability-token"
        try:
            token = tf.read_text(encoding="utf-8-sig").strip()
        except OSError:
            note = f"no capability token at {tf} yet: open the project once with EngineWire enabled"
        if not explicit:
            ep = read_endpoint(root)
            if ep is not None:
                if ep["state"] == "listening" and _pid_alive(ep["pid"]):
                    target_url = f"http://127.0.0.1:{ep['port']}/mcp"
                else:
                    gone = "closed" if ep["state"] == "closed_cleanly" else f"(process {ep['pid']}) is no longer running"
                    return Target("", "", f"Saved/MCP/endpoint.json says the editor {gone}: open the project in Unreal")
    if token and not _is_loopback(target_url):
        return Target(target_url, "", "Atlas only sends the capability token to this computer (127.0.0.1). For an "
                                      "editor on another machine use an SSH tunnel: ssh -L 3000:127.0.0.1:3000 <host>")
    return Target(target_url, token, note)


async def enginewire_call(target: Target, arguments: dict[str, Any], timeout: float = 120.0) -> tuple[str, bool]:
    if not target.url:
        raise UnrealError(target.note or "EngineWire is not available")
    headers = {"X-MCP-Capability-Token": target.token} if target.token else {}
    try:
        async with HttpSession(target.url, headers) as s:
            await s.initialize(timeout=10.0)
            res = await s.call_tool("unreal", arguments, timeout=timeout)
    except McpError as exc:
        hint = f" ({target.note})" if target.note and "refused" in str(exc) else ""
        raise UnrealError(f"EngineWire: {exc}{hint}") from exc
    return tool_result_text(res)


_READ_ACTION = re.compile(r"^(get|list|find|search|read|inspect|query|describe|info|status|count|exists|validate|check)(_|$)", re.I)
_DESTRUCTIVE_WORD = re.compile(r"delete|remove|destroy|clear|reset|purge|overwrite|wipe|discard|revert|uninstall|"
                               r"kill|quit|shutdown|exit|close_editor|force", re.I)


_CODE_WORD = re.compile(r"python|script|console|exec|eval|shell|command|cmd|terminal|subprocess|plugin_install|build|"
                        r"cook|package|launch", re.I)


def enginewire_risk(tool: str, action: str, consent: Any) -> Risk:
    """EngineWire asks for consent on every destructive capability; Atlas always asks the user for those too."""
    if consent:
        return Risk.DESTRUCTIVE
    if _DESTRUCTIVE_WORD.search(f"{tool} {action}"):
        return Risk.DESTRUCTIVE
    if _CODE_WORD.search(f"{tool} {action}"):
        return Risk.EXECUTE  # Python or console commands in the editor can do anything on the PC: always ask
    if _READ_ACTION.match(action or ""):
        return Risk.READ
    return Risk.CONTROL


# --------------------------------------------------------------------------- status


async def probe(settings: Any) -> dict[str, Any]:
    """Which bridge answers. Never raises."""
    port = int(getattr(settings, "unreal_tcp_port", DEFAULT_TCP_PORT) or DEFAULT_TCP_PORT)
    project = getattr(settings, "unreal_project", "") or ""
    target = enginewire_target(project, getattr(settings, "unreal_mcp_url", DEFAULT_MCP_URL) or DEFAULT_MCP_URL)

    async def tcp() -> dict[str, Any]:
        try:
            r = await UnrealTcp(port=port, timeout=5.0, connect_timeout=1.5).send("ping")
            return {"ok": True, "port": port, "detail": f"UnrealMCP plugin answered on 127.0.0.1:{port} ({r.get('message', 'ok')})"}
        except UnrealError as exc:
            return {"ok": False, "port": port, "detail": str(exc)}

    async def http() -> dict[str, Any]:
        out: dict[str, Any] = {"ok": False, "url": target.url, "token": bool(target.token), "note": target.note}
        if not target.url:
            out["detail"] = target.note
            return out
        headers = {"X-MCP-Capability-Token": target.token} if target.token else {}
        try:
            async with HttpSession(target.url, headers) as s:
                await asyncio.wait_for(s.initialize(timeout=4.0), 6.0)
                tools = await asyncio.wait_for(s.list_tools(), 6.0)
                names = [t.get("name") for t in tools]
                info = s.server_info
            out |= {"ok": True, "server": info.get("name"), "version": info.get("version"), "tools": names,
                    "detail": f"EngineWire answered at {target.url}" + (f" (version {info.get('version')})" if info.get("version") else "")}
            if "unreal" not in names:
                out["detail"] += "; it does not offer the 'unreal' tool, so it is probably an older 0.5 plugin. Update to 0.6"
        except (McpError, asyncio.TimeoutError) as exc:
            out["detail"] = (str(exc) or "no answer in time") + (f"; {target.note}" if target.note else "")
        return out

    t, h = await asyncio.gather(tcp(), http())
    return {"unrealmcp": t, "enginewire": h, "project": project, "connected": t["ok"] or h["ok"]}


def _clip(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "\n[cut: the answer was longer]"


def _catalogue(words: list[str]) -> list[str]:
    rows = []
    for name, (risk, what, params) in COMMANDS.items():
        hay = f"{name} {what} {params}".lower().replace("_", " ")
        if not words or all(w in hay for w in words) or (len(words) > 1 and sum(w in hay for w in words) >= len(words) - 1):
            rows.append(f"- {name} ({risk.value}): {what} Parameters: {params}.")
    return rows


# --------------------------------------------------------------------------- tools


def build_unreal_tools(settings: Any) -> dict[str, Tool]:
    def tcp() -> UnrealTcp:
        return UnrealTcp(port=int(getattr(settings, "unreal_tcp_port", DEFAULT_TCP_PORT) or DEFAULT_TCP_PORT))

    def target() -> Target:
        return enginewire_target(getattr(settings, "unreal_project", "") or "",
                                 getattr(settings, "unreal_mcp_url", DEFAULT_MCP_URL) or DEFAULT_MCP_URL)

    async def status(a: dict[str, Any]) -> ToolResult:
        st = await probe(settings)
        lines = [("Connected. " if st["connected"] else "Not connected. ") + "Unreal bridges:",
                 f"- EngineWire (MCP, port 3000): {'yes' if st['enginewire']['ok'] else 'no'} - {st['enginewire'].get('detail', '')}",
                 f"- UnrealMCP plugin (TCP {st['unrealmcp']['port']}): {'yes' if st['unrealmcp']['ok'] else 'no'} - {st['unrealmcp']['detail']}"]
        if not st["connected"]:
            lines.append("To connect: open the project in the Unreal Editor with EngineWire or UnrealMCP enabled. "
                         "gamedev_learn('unreal') has the set-up steps.")
        return ToolResult(True, "\n".join(lines), st)

    async def find(a: dict[str, Any]) -> ToolResult:
        q = str(a.get("query") or "").strip()
        words = [w for w in re.findall(r"[a-z0-9]+", q.lower()) if len(w) > 1]
        parts, data = [], {}
        t = target()
        if t.url:
            try:
                text, err = await enginewire_call(t, {"operation": "search", "query": q}, timeout=30.0)
                parts.append(wrap_untrusted("unreal:enginewire", _clip(text)).render())
                data["enginewire"] = not err
            except UnrealError as exc:
                data["enginewire_error"] = str(exc)
        rows = _catalogue(words)
        if rows:
            parts.append("UnrealMCP plugin commands (use unreal_run with command and params):\n" + "\n".join(rows))
        if not parts:
            msg = "Nothing matched." + (f" EngineWire did not answer: {data['enginewire_error']}." if "enginewire_error" in data else "")
            return ToolResult(True, msg + " Try other words, or call unreal_status.", data)
        return ToolResult(True, "\n\n".join(parts), data)

    async def describe(a: dict[str, Any]) -> ToolResult:
        cmd = str(a.get("command") or "").strip()
        if cmd:
            if cmd not in COMMANDS:
                raise ToolError(f"UnrealMCP has no command {cmd!r}. Use unreal_find to look it up.")
            risk, what, params = COMMANDS[cmd]
            return ToolResult(True, f"{cmd} ({risk.value}): {what}\nParameters: {params}.", {"command": cmd})
        tool, action = str(a.get("tool") or "").strip(), str(a.get("action") or "").strip()
        if not tool:
            raise ToolError("Give command (UnrealMCP) or tool and action (EngineWire).")
        args: dict[str, Any] = {"operation": "describe", "tool": tool}
        if action:
            args["action"] = action
        text, err = await enginewire_call(target(), args, timeout=30.0)
        return ToolResult(not err, wrap_untrusted("unreal:enginewire", _clip(text)).render(), {"tool": tool, "action": action})

    def _consent(raw: Any) -> Any:
        if isinstance(raw, str) and raw.strip().startswith("{"):
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return raw
        return raw

    async def run(a: dict[str, Any]) -> ToolResult:
        params = a.get("params") or {}
        if not isinstance(params, dict):
            raise ToolError("params must be an object")
        cmd = str(a.get("command") or "").strip()
        if cmd:
            try:
                res = await tcp().send(cmd, params)
            except UnrealError as exc:
                return ToolResult(False, f"Unreal ({cmd}): {exc}", {"command": cmd})
            text = json.dumps(res, ensure_ascii=False, indent=1)
            return ToolResult(True, wrap_untrusted(f"unreal:{cmd}", _clip(text)).render(), {"command": cmd})
        tool, action = str(a.get("tool") or "").strip(), str(a.get("action") or "").strip()
        if not tool or not action:
            raise ToolError("Give command and params (UnrealMCP), or tool, action and params (EngineWire).")
        args: dict[str, Any] = {"operation": "execute", "tool": tool, "action": action, "params": params}
        consent = _consent(a.get("consent"))
        if consent:
            args["consent"] = consent
        try:
            text, err = await enginewire_call(target(), args)
        except UnrealError as exc:
            return ToolResult(False, str(exc), {"tool": tool, "action": action})
        return ToolResult(not err, wrap_untrusted(f"unreal:{tool}.{action}", _clip(text)).render(),
                          {"tool": tool, "action": action, "error": err})

    def run_risk(a: dict[str, Any]) -> Risk:
        cmd = str(a.get("command") or "").strip()
        if cmd:
            return COMMANDS[cmd][0] if cmd in COMMANDS else Risk.DESTRUCTIVE  # unknown: always ask
        return enginewire_risk(str(a.get("tool") or ""), str(a.get("action") or ""), a.get("consent"))

    s = {"type": "string"}
    return {
        "unreal_status": Tool("unreal_status", "Check whether Atlas can reach the open Unreal Editor (EngineWire or the "
                              "UnrealMCP plugin) and what to do if not.", _obj({}, []), lambda a: Risk.READ, status, "unreal"),
        "unreal_find": Tool("unreal_find", "Find the Unreal Editor capability for a job, from two to four plain words "
                            "('spawn actor', 'point light', 'create blueprint').", _obj({"query": s}, ["query"]),
                            lambda a: Risk.READ, find, "unreal"),
        "unreal_describe": Tool("unreal_describe", "Exact parameters of one Unreal capability: command for the UnrealMCP "
                                "plugin, or tool and action for EngineWire (its answer may include a consent grant "
                                "needed to run it).", _obj({"command": s, "tool": s, "action": s}, []),
                                lambda a: Risk.READ, describe, "unreal"),
        "unreal_run": Tool("unreal_run", "Run one Unreal Editor capability: command and params for the UnrealMCP plugin, "
                           "or tool, action and params for EngineWire (plus consent when describe gave one). Positions "
                           "are in centimetres, Z up. Changes need the user's approval; deletes always do.",
                           _obj({"command": s, "tool": s, "action": s, "params": {"type": "object"}, "consent": s}, []),
                           run_risk, run, "unreal"),
    }
