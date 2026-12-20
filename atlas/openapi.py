"""Turn a web API into tools: give Atlas an API's OpenAPI description (a link to its openapi.json, or the file in
Atlas's folder) and each of its endpoints becomes a tool Atlas can use. The API's key, if it needs one, is kept
protected like the AI keys.

Rules: the description must be JSON (most APIs publish openapi.json); the API must use HTTPS (plain HTTP only on this
computer); at most 40 endpoints per API; every call asks first (it goes online), and a call that changes something
(anything but reading) says so. What an API answers is treated as untrusted text.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path
from typing import Any, Callable

import httpx

from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

MAX_OPS = 40
METHODS = ("get", "post", "put", "patch", "delete")


def _slug(text: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", text.lower())).strip("_")[:40] or "op"


def operations(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The endpoints of an OpenAPI description, each with its parameters (path, query, and a JSON body's fields)."""
    if not isinstance(spec, dict) or not str(spec.get("openapi") or spec.get("swagger") or "").strip():
        raise ToolError("That is not an OpenAPI description.")
    ops = []
    for path, item in (spec.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        shared = item.get("parameters") or []
        for method in METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            params = []
            for p in [*shared, *(op.get("parameters") or [])]:
                if isinstance(p, dict) and p.get("in") in ("path", "query") and p.get("name"):
                    sch = p.get("schema") or {}
                    params.append({"name": str(p["name"]), "in": p["in"], "required": bool(p.get("required") or p["in"] == "path"),
                                   "type": sch.get("type") if sch.get("type") in ("string", "integer", "number", "boolean") else "string",
                                   "description": str(p.get("description") or "")[:150]})
            body = {}
            content = ((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}
            for k, v in ((content.get("schema") or {}).get("properties") or {}).items():
                body[k] = {"type": v.get("type") if v.get("type") in ("string", "integer", "number", "boolean") else "string",
                           "description": str(v.get("description") or "")[:150]}
            ops.append({"id": _slug(op.get("operationId") or f"{method} {path}"), "method": method.upper(), "path": path,
                        "summary": str(op.get("summary") or op.get("description") or f"{method.upper()} {path}")[:200],
                        "params": params, "body": body,
                        "body_required": list(((content.get("schema") or {}).get("required") or []))})
    if not ops:
        raise ToolError("That description has no endpoints.")
    return ops[:MAX_OPS]


def base_url(spec: dict[str, Any], given: str = "") -> str:
    url = (given or ((spec.get("servers") or [{}])[0].get("url") or "")).rstrip("/")
    if not re.match(r"^https://[^/\s]+", url) and not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?(/|$)", url):
        raise ToolError("The API must use HTTPS (plain HTTP only for something on this computer).")
    return url


def key_header(spec: dict[str, Any]) -> tuple[str, str]:
    """Where the key goes: ("header", "X-API-Key"), ("bearer", "Authorization") or ("", "") for none."""
    for s in ((spec.get("components") or {}).get("securitySchemes") or {}).values():
        if s.get("type") == "apiKey" and s.get("in") == "header" and s.get("name"):
            return "header", str(s["name"])
        if s.get("type") == "http" and str(s.get("scheme", "")).lower() == "bearer":
            return "bearer", "Authorization"
    return "", ""


class Apis:
    """The APIs added, kept in apis.json (their description and address; keys are kept with the settings)."""

    def __init__(self, path: Path):
        self.path = path

    def all(self) -> dict[str, Any]:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self, apis: dict[str, Any]) -> None:
        from .config import write_private

        write_private(self.path, json.dumps(apis))


def make_tools(name: str, api: dict[str, Any], key: Callable[[], str],
               client: Callable[[], httpx.AsyncClient] | None = None) -> dict[str, Tool]:
    out = {}
    for op in api["ops"]:
        tool_name = f"api_{name}_{op['id']}"[:64]
        props: dict[str, Any] = {p["name"]: {"type": p["type"], "description": p["description"]} for p in op["params"]}
        props.update({k: v for k, v in op["body"].items() if k not in props})
        required = [p["name"] for p in op["params"] if p["required"]] + [k for k in op["body_required"] if k in props]

        async def call(a, op=op):
            path = op["path"]
            for p in op["params"]:
                if p["in"] == "path":
                    if a.get(p["name"]) in (None, ""):
                        raise ToolError(f"{p['name']} is needed.")
                    path = path.replace("{" + p["name"] + "}", urllib.parse.quote(str(a[p["name"]]), safe=""))
            query = {p["name"]: a[p["name"]] for p in op["params"] if p["in"] == "query" and a.get(p["name"]) not in (None, "")}
            body = {k: a[k] for k in op["body"] if k in a} if op["body"] else None
            headers = {"Accept": "application/json", "User-Agent": "Atlas"}
            kind, header = api.get("auth", ["", ""])
            if kind:
                k = key()
                if not k:
                    raise ToolError(f"The {name} API needs its key: add it in Settings, Web APIs.")
                headers[header] = f"Bearer {k}" if kind == "bearer" else k
            c = client() if client else httpx.AsyncClient(timeout=30, follow_redirects=False)
            try:
                r = await c.request(op["method"], api["base"] + path, params=query, json=body, headers=headers)
            except httpx.HTTPError as exc:
                raise ToolError(f"Could not reach the {name} API.") from exc
            finally:
                await c.aclose()
            text = r.text[:12000]
            if r.status_code >= 400:
                raise ToolError(f"The {name} API answered with an error ({r.status_code}): {text[:300]}")
            return ToolResult(True, wrap_untrusted(f"the {name} API", text).render())

        changes = op["method"] != "GET"
        out[tool_name] = Tool(tool_name, f"{name} API: {op['summary']}" + (" (changes something there)" if changes else ""),
                              _obj(props, required), lambda a: Risk.EXTERNAL, call)
    return out


def build_openapi_tools(apis: Apis, tools: dict[str, Tool], keys: Callable[[], dict[str, str]],
                        set_key: Callable[[str, str], None]) -> dict[str, Tool]:
    def register(name: str, api: dict[str, Any]) -> int:
        for t in [t for t in tools if t.startswith(f"api_{name}_")]:
            tools.pop(t)
        made = make_tools(name, api, lambda: keys().get(name, ""))
        tools.update(made)
        return len(made)

    for n, a in apis.all().items():  # the APIs added before
        try:
            register(n, a)
        except (KeyError, ToolError):
            continue

    async def add(a):
        from . import builtin

        name = _slug(str(a.get("name") or ""))[:20]
        src = str(a.get("source") or "").strip()
        if not name or not src:
            raise ToolError("Give the API a short name and its OpenAPI description (a link or a file in Atlas's folder).")
        if src.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
                try:
                    r = await c.get(src)
                except httpx.HTTPError as exc:
                    raise ToolError("Could not fetch that description.") from exc
            raw = r.text
        else:
            p = builtin.inside(src)
            if not p.is_file():
                raise builtin.missing(src)
            raw = p.read_text(encoding="utf-8", errors="replace")
        try:
            spec = json.loads(raw[:5_000_000])
        except ValueError as exc:
            raise ToolError("The description must be JSON (look for openapi.json).") from exc
        api = {"base": base_url(spec, str(a.get("base_url") or "")), "ops": operations(spec), "auth": list(key_header(spec)),
               "title": str((spec.get("info") or {}).get("title") or name)[:80]}
        if a.get("key"):
            set_key(name, str(a["key"]).strip())
        all_ = apis.all()
        all_[name] = api
        apis.save(all_)
        n = register(name, api)
        needs = f" It needs a key ({api['auth'][1]})" + (" - saved." if a.get("key") else ": add it in Settings, Web APIs.") \
            if api["auth"][0] else ""
        return ToolResult(True, f"Added the {api['title']} API as {n} tool(s) named api_{name}_…; each call asks first.{needs}")

    async def lst(a):
        all_ = apis.all()
        return ToolResult(True, "\n".join(f"- {n}: {x['title']} ({len(x['ops'])} endpoints, {x['base']})"
                                          for n, x in all_.items()) or "No web APIs added yet.")

    async def remove(a):
        name = _slug(str(a.get("name") or ""))
        all_ = apis.all()
        if name not in all_:
            raise ToolError("No API by that name.")
        all_.pop(name)
        apis.save(all_)
        for t in [t for t in tools if t.startswith(f"api_{name}_")]:
            tools.pop(t)
        set_key(name, "")
        return ToolResult(True, f"Removed the {name} API and its key.")

    s = {"type": "string"}
    return {
        "api_add": Tool("api_add", "Turn a web API into tools from its OpenAPI description (JSON link or file); its key, "
                        "if any, is kept protected.", _obj({"name": s, "source": s, "key": s, "base_url": s},
                                                           ["name", "source"]), lambda a: Risk.WRITE, add),
        "api_list": Tool("api_list", "The web APIs added as tools.", _obj({}, []), lambda a: Risk.READ, lst),
        "api_remove": Tool("api_remove", "Remove an added web API, its tools and its key.", _obj({"name": s}, ["name"]),
                           lambda a: Risk.WRITE, remove),
    }
