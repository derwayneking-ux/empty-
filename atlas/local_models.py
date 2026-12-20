"""Managing the local AI's models (Ollama): which are installed, getting a new one, removing one.

Listing asks nothing. Downloading a model (often several gigabytes) and removing one ask first. Atlas only talks to
the Ollama on this computer (127.0.0.1), never through a proxy.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from .config import PROVIDERS
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,80}(/[a-z0-9][a-z0-9._-]{0,80})?(:[a-zA-Z0-9._-]{1,60})?")
SUGGESTED = {
    "llama3.2": "General chat and tools, about 2 GB (the default)",
    "qwen2.5:7b": "Stronger reasoning and tools, about 4.7 GB",
    "gemma3:4b": "Chat and can look at pictures and screenshots, about 3.3 GB",
    "moondream": "Smallest model that can look at pictures (reads text well, colours less so), about 1.7 GB",
    "llava": "Can look at pictures and screenshots, about 4.7 GB",
}
# Models that can see, by name, for an Ollama too old to say so itself
VISION_NAMES = ("llava", "vision", "moondream", "minicpm-v", "qwen2.5vl", "qwen2.5-vl", "granite3.2-vision")


def base_url() -> str:
    return PROVIDERS["ollama"]["base_url"].removesuffix("/v1")


def _client(timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=base_url(), timeout=timeout, trust_env=False, follow_redirects=False)


def check_name(name: str) -> str:
    name = name.strip()
    if not _NAME.fullmatch(name):
        raise ToolError("That is not a model name (for example llama3.2 or qwen2.5:7b).")
    return name


def ollama_cli() -> str | None:
    import os
    import shutil
    import sys
    from pathlib import Path

    exe = shutil.which("ollama")
    if not exe and sys.platform == "win32":
        p = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        exe = str(p) if p.is_file() else None
    return exe


async def create_from_gguf(name: str, gguf: "Path") -> None:  # noqa: F821 - only a type name
    """Add a GGUF model file to Ollama under a name (ollama create with a one-line Modelfile)."""
    import asyncio
    import subprocess
    import tempfile
    from pathlib import Path

    exe = ollama_cli()
    if not exe:
        raise ToolError("The local AI (Ollama) is not installed. Install it from ollama.com first.")
    with tempfile.TemporaryDirectory() as tmp:
        mf = Path(tmp) / "Modelfile"
        mf.write_text(f'FROM "{Path(gguf).resolve()}"\n', encoding="utf-8")
        r = await asyncio.to_thread(subprocess.run, [exe, "create", name, "-f", str(mf)], capture_output=True,
                                    text=True, timeout=1800, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise ToolError("Ollama could not add the model: " + (r.stderr or r.stdout or "").strip()[-300:])


async def running() -> list[dict[str, Any]]:
    """The models Ollama has loaded now, with how much of each sits in the graphics card's memory."""
    async with _client(10) as c:
        r = await c.get("/api/ps")
    r.raise_for_status()
    return [{"name": m.get("name", ""), "size": m.get("size") or 0, "size_vram": m.get("size_vram") or 0}
            for m in r.json().get("models", [])]


async def installed() -> list[dict[str, Any]]:
    try:
        async with _client(10) as c:
            r = await c.get("/api/tags")
    except httpx.HTTPError as exc:
        raise ToolError("The local AI (Ollama) is not running. Install it from ollama.com and start it.") from exc
    if r.status_code != 200:
        raise ToolError(f"Ollama answered with an error ({r.status_code}).")
    out = []
    for m in r.json().get("models", []):
        d = m.get("details") or {}
        out.append({"name": m.get("name", ""), "size_gb": round((m.get("size") or 0) / 1e9, 1),
                    "parameters": d.get("parameter_size", ""), "family": d.get("family", ""),
                    "modified": (m.get("modified_at") or "")[:10]})
    return sorted(out, key=lambda m: m["name"])


async def vision_model() -> str | None:
    """The first installed local model that can look at pictures, or None. Ollama says which can ("vision" among a
    model's capabilities); an older Ollama that does not say is judged by the model's name."""
    try:
        models = await installed()
    except ToolError:
        return None
    async with _client(20) as c:
        for m in models:
            try:
                r = await c.post("/api/show", json={"model": m["name"]})
                caps = r.json().get("capabilities") if r.status_code == 200 else None
            except (httpx.HTTPError, ValueError, AttributeError):
                caps = None
            if isinstance(caps, list):
                if "vision" in caps:
                    return m["name"]
            elif any(v in m["name"].lower() for v in VISION_NAMES):
                return m["name"]
    return None


async def pull(name: str, timeout: float = 3600) -> str:
    name = check_name(name)
    try:
        async with _client(timeout) as c:
            r = await c.post("/api/pull", json={"model": name, "stream": False})
    except httpx.HTTPError as exc:
        raise ToolError(f"Downloading {name} did not finish ({type(exc).__name__}).") from exc
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code != 200 or data.get("status") != "success":
        raise ToolError(f"Ollama could not get {name}: {data.get('error') or r.text[:200]}")
    return name


async def remove(name: str) -> str:
    name = check_name(name)
    try:
        async with _client(30) as c:
            r = await c.request("DELETE", "/api/delete", json={"model": name})
    except httpx.HTTPError as exc:
        raise ToolError("The local AI (Ollama) is not running.") from exc
    if r.status_code == 404:
        raise ToolError(f"{name} is not installed.")
    if r.status_code != 200:
        raise ToolError(f"Ollama could not remove {name} ({r.status_code}).")
    return name


def build_local_model_tools() -> dict[str, Tool]:
    s = {"type": "string"}

    async def lst(a):
        ms = await installed()
        lines = [f"- {m['name']} ({m['parameters'] or '?'} parameters, {m['size_gb']} GB)" for m in ms]
        have = {m["name"].split(":")[0] for m in ms}
        tips = [f"- {k}: {v}" for k, v in SUGGESTED.items() if k.split(":")[0] not in have]
        return ToolResult(True, ("Installed local models:\n" + "\n".join(lines) if lines else "No local models yet.")
                          + ("\nWorth getting:\n" + "\n".join(tips) if tips else ""))

    async def get(a):
        return ToolResult(True, f"Downloaded {await pull(str(a.get('name', '')))}. Choose it in Settings to use it.")

    async def rm(a):
        return ToolResult(True, f"Removed {await remove(str(a.get('name', '')))}.")

    return {
        "local_models": Tool("local_models", "List the local AI models installed in Ollama, and suggest useful ones.",
                             _obj({}, []), lambda a: Risk.READ, lst),
        "local_model_get": Tool("local_model_get", "Download a local AI model into Ollama (often several GB). The user "
                                "approves it.", _obj({"name": s}, ["name"]), lambda a: Risk.EXECUTE, get),
        "local_model_remove": Tool("local_model_remove", "Remove a local AI model from Ollama to free disk space. The "
                                   "user approves it.", _obj({"name": s}, ["name"]), lambda a: Risk.WRITE, rm),
    }
