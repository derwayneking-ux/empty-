"""Restore points: before Atlas installs a program (a big change to Windows), it makes a Windows restore point, so
System Restore can take the computer back if something goes wrong. At most one a day, as Windows itself allows.

Making one needs administrator rights, so Windows shows its own "Do you want to allow..." prompt. If you say no, or
System Restore is turned off, Atlas says so and the install still asks you as usual. File changes Atlas makes are
already kept as versions (undo), so they need no restore point.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

_PS = r"""
$ErrorActionPreference = 'Stop'
$r = try {
  Checkpoint-Computer -Description $name -RestorePointType MODIFY_SETTINGS -WarningVariable w -WarningAction SilentlyContinue
  if ($w) { 'SKIPPED|' + ($w -join ' ') } else { 'MADE|' }
} catch { 'FAILED|' + $_.Exception.Message }
$r | Out-File -FilePath $out -Encoding utf8
"""

def _record(data: Path) -> Path:
    return data / "restore_points.json"


def made_today(data: Path, now: float | None = None) -> bool:
    try:
        last = json.loads(_record(data).read_text(encoding="utf-8")).get("at", 0)
    except (OSError, ValueError):
        return False
    return time.strftime("%Y-%m-%d", time.localtime(last)) == time.strftime("%Y-%m-%d", time.localtime(now or time.time()))


def parse(out: str) -> tuple[str, str]:
    """('made' | 'skipped' | 'failed', why) from the PowerShell result line."""
    line = next((ln.strip() for ln in out.splitlines() if ln.strip().startswith(("MADE|", "SKIPPED|", "FAILED|"))), "")
    if not line:
        return "failed", (out.strip()[-300:] or "Windows gave no answer (the admin prompt was probably refused).")
    kind, _, why = line.partition("|")
    return kind.lower(), why.strip()


def make(name: str, data: Path, run=None) -> tuple[str, str]:
    """Make a restore point (Windows asks for admin rights). Returns (result, a plain sentence)."""
    if sys.platform != "win32":
        return "failed", "Restore points are a Windows feature."
    if run is None:
        def run(script: str) -> str:
            def quote(x: str) -> str:  # a PowerShell single-quoted string
                return "'" + x.replace("'", "''") + "'"

            with tempfile.TemporaryDirectory() as tmp:
                ps1, out = Path(tmp) / "rp.ps1", Path(tmp) / "rp.txt"
                # the name and where to write the result are in the script itself: an elevated PowerShell does not
                # reliably see Atlas's environment
                ps1.write_text(f"$name = {quote(name)}\n$out = {quote(str(out))}\n" + script, encoding="utf-8-sig")
                # Windows shows its own admin prompt; the path is quoted inside, as PowerShell 5 does not quote it
                subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                "Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList "
                                f"'-NoProfile','-ExecutionPolicy','Bypass','-File','\"{ps1}\"'"],
                               capture_output=True, text=True, timeout=600,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return out.read_text(encoding="utf-8-sig", errors="replace") if out.is_file() else ""
    kind, why = parse(run(_PS))
    if kind == "made":
        _record(data).write_text(json.dumps({"at": time.time(), "name": name}), encoding="utf-8")
        return kind, f"Made a Windows restore point \"{name}\"."
    if kind == "skipped":
        return kind, "Windows already made a restore point in the last 24 hours, so it kept that one."
    if "disabled" in why.lower() or "service cannot be started" in why.lower():
        return kind, "System Restore is turned off on this computer (Control Panel, System, System Protection)."
    return kind, "No restore point was made: " + why


def before_big_change(what: str, data: Path, enabled: bool, run=None) -> str:
    """Called before an install: one restore point a day, quietly skipped when off. Returns a note for the answer."""
    if not enabled or sys.platform != "win32" or made_today(data):
        return ""
    _, note = make(f"Atlas: before {what}"[:60], data, run)
    return note


def build_restore_tools(data: Path) -> dict[str, Tool]:
    async def go(a):
        import asyncio

        name = str(a.get("name") or "Atlas restore point").strip()[:60]
        kind, note = await asyncio.to_thread(make, name, data)
        if kind == "failed":
            raise ToolError(note)
        return ToolResult(True, note)

    return {
        "restore_point_make": Tool("restore_point_make", "Make a Windows restore point now (Windows asks for admin "
                                   "rights), before a risky change to the computer.",
                                   _obj({"name": {"type": "string"}}, []), lambda a: Risk.EXECUTE, go),
    }
