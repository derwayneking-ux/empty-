"""`atlas mcp ...`: manage the MCP servers Atlas may use, from a terminal. The commands and options follow OpenClaw's
(`openclaw mcp add NAME --url ... --include 'search,read_*'`, `openclaw mcp doctor NAME --probe`), so lines from its
docs work after swapping the program name.

    atlas mcp list
    atlas mcp add docs --url https://mcp.example.com/mcp --transport streamable-http --include 'search,read_*'
    atlas mcp add local-tools --command node --arg ./dist/mcp-server.js --cwd /srv/openclaw-tools
    atlas mcp doctor docs --probe
    atlas mcp disable docs | enable docs | remove docs
    atlas mcp import servers.json        (a config from Claude Desktop, OpenClaw or VS Code; "-" reads stdin)
"""

from __future__ import annotations

import asyncio
import json
import shlex
import sys
from pathlib import Path
from typing import TextIO

from .mcp import McpError, McpRegistry, parse_add_command
from .tools import ToolError

USAGE = __doc__.split("\n\n", 1)[1]


def _show(cfg_public: dict, out: TextIO) -> None:
    where = cfg_public.get("url") or " ".join([cfg_public.get("command", ""), *cfg_public.get("args", [])])
    flags = [] if cfg_public.get("enabled", True) else ["off"]
    flt = cfg_public.get("toolFilter") or {}
    if flt.get("include"):
        flags.append("only " + ",".join(flt["include"]))
    if flt.get("exclude"):
        flags.append("never " + ",".join(flt["exclude"]))
    print(f"{cfg_public['name']:<20} {cfg_public['transport']:<6} {where}" + (f"  [{'; '.join(flags)}]" if flags else ""),
          file=out)


def run(argv: list[str], registry_path: Path, out: TextIO = sys.stdout, stdin: TextIO = sys.stdin) -> int:
    reg = McpRegistry(registry_path)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE, file=out)
        return 0
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd == "list":
            servers = reg.servers()
            if not servers:
                print(f"No MCP servers yet ({reg.path}).", file=out)
            for s in servers.values():
                _show(s.public(), out)
            return 0
        if cmd == "add":
            name, raw = parse_add_command("add " + " ".join(shlex.quote(a) for a in rest))
            cfg = reg.upsert(name, raw)
            print(f"Added {name}.", file=out)
            _show(cfg.public(), out)
            print(f"Check it with: atlas mcp doctor {name} --probe", file=out)
            return 0
        if cmd in ("remove", "rm"):
            if not rest:
                raise McpError("which server? atlas mcp remove NAME")
            if not reg.remove(rest[0]):
                raise McpError(f"no server called {rest[0]!r}")
            print(f"Removed {rest[0]}.", file=out)
            return 0
        if cmd in ("enable", "disable"):
            if not rest:
                raise McpError(f"which server? atlas mcp {cmd} NAME")
            reg.set_enabled(rest[0], cmd == "enable")
            print(f"{rest[0]} is now {'on' if cmd == 'enable' else 'off'}.", file=out)
            return 0
        if cmd == "import":
            if not rest:
                raise McpError("atlas mcp import FILE (or - for what you paste)")
            text = stdin.read() if rest[0] == "-" else Path(rest[0]).read_text(encoding="utf-8")
            added = reg.import_text(text)
            print("Added: " + ", ".join(added), file=out)
            return 0
        if cmd == "doctor":
            probe = "--probe" in rest
            names = [a for a in rest if not a.startswith("-")] or list(reg.servers())
            if not names:
                print("No MCP servers to check.", file=out)
                return 0
            ok = True
            for name in names:
                report = asyncio.run(reg.doctor(name, probe=probe))
                ok = ok and report["ok"]
                print(f"{name}: {'OK' if report['ok'] else 'PROBLEM'}", file=out)
                for c in report["checks"]:
                    mark = {True: "ok  ", False: "FAIL", None: "warn"}[c["ok"]]
                    print(f"  {mark} {c['check']}: {c['detail']}", file=out)
                if "--json" in rest:
                    print(json.dumps(report, indent=2), file=out)
            return 0 if ok else 1
        raise McpError(f"unknown command {cmd!r}\n\n{USAGE}")
    except (McpError, ToolError, OSError) as exc:
        print(f"atlas mcp: {exc}", file=sys.stderr)
        return 2
