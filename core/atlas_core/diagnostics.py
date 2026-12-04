"""Self-check: one plain report of what works in Atlas and what doesn't, with the fix for each problem.

Every check looks at the real thing (the database file, the disk, the browser files, the local brain's address) and
says ok / warning / problem. Nothing is changed. A diagnostics file for sending to someone else can be written with
every key, card number, email address and phone number removed.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import psutil

OK, WARN, BAD = "ok", "warning", "problem"


def _row(name: str, state: str, detail: str, fix: str = "") -> dict[str, str]:
    return {"check": name, "state": state, "detail": detail, "fix": fix}


def check_brains(settings: Any, router: Any) -> list[dict[str, str]]:
    names = [n for n, c in settings.providers.items() if c.configured]
    online = [n for n in names if not settings.providers[n].local]
    rows = []
    if not names:
        rows.append(_row("AI brains", BAD, "No brain is set up, so Atlas can't think.",
                         "Paste a free Groq key on the welcome screen or in Settings, AI brains."))
    else:
        rows.append(_row("AI brains", OK if len(names) > 1 else WARN, f"Set up: {', '.join(names)}.",
                         "" if len(names) > 1 else "Add a second free brain (Gemini) in Settings, so Atlas can switch when one is busy."))
    use = router.usage() if router is not None else {"cooling": {}, "cooling_why": {}}
    if use["cooling"]:
        why = {"rate_minute": "minute limit", "quota_day": "daily allowance used", "auth": "key refused",
               "unavailable": "service down"}
        parts = [f"{k} ({why.get(use['cooling_why'].get(k, ''), use['cooling_why'].get(k, 'resting'))}, back in about {max(1, v // 60)} min)"
                 for k, v in sorted(use["cooling"].items())]
        refused = any(use["cooling_why"].get(k) == "auth" for k in use["cooling"])
        rows.append(_row("Brains resting", BAD if refused else WARN, "; ".join(parts) + ".",
                         "Check the key in Settings, AI brains." if refused else "Atlas waits and switches by itself."))
    if "groq" not in names:
        rows.append(_row("Speech to text", WARN, "Needs a Groq key; typing still works.", "Add a Groq key in Settings."))
    if online and not any(settings.providers[n].local for n in names):
        rows.append(_row("Offline brain", WARN, "No brain on this computer, so Atlas can't think without the internet "
                         "or in Privacy Mode.", "Optional: install Ollama and set it up in Settings, AI brains."))
    return rows


async def check_local_brain(settings: Any) -> list[dict[str, str]]:
    cfg = next((c for c in settings.providers.values() if c.local and c.configured), None)
    if cfg is None:
        return []
    url = cfg.base_url.rstrip("/") + "/models"
    try:
        async with httpx.AsyncClient(timeout=3) as c:
            r = await c.get(url)
        if r.status_code == 200:
            return [_row("Local brain", OK, f"Ollama answers at {cfg.base_url}.")]
        return [_row("Local brain", BAD, f"Ollama answered {r.status_code} at {cfg.base_url}.", "Restart Ollama.")]
    except httpx.HTTPError as exc:
        return [_row("Local brain", BAD, f"Ollama isn't answering at {cfg.base_url} ({type(exc).__name__}).",
                     "Start Ollama (it runs in the system tray), then try again.")]


def check_storage(settings: Any, db_path: Path) -> list[dict[str, str]]:
    rows = []
    data = Path(settings.data_dir)
    try:
        data.mkdir(parents=True, exist_ok=True)
        probe = data / f".write-test-{os.getpid()}"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        free = psutil.disk_usage(str(data)).free
        gb = free / 1024 ** 3
        rows.append(_row("Disk space", OK if gb >= 2 else (WARN if gb >= 0.5 else BAD), f"{gb:.1f} GB free where Atlas keeps its data.",
                         "" if gb >= 2 else "Free some space: Atlas can tidy temporary files for you (cleanup_temp_files)."))
    except OSError as exc:
        rows.append(_row("Data folder", BAD, f"Atlas can't write to {data}: {exc}.", "Check the folder's permissions."))
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
        try:
            res = con.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            con.close()
        mb = db_path.stat().st_size / 1024 ** 2
        rows.append(_row("Database", OK if res == "ok" else BAD, f"Integrity check: {res}; {mb:.1f} MB.",
                         "" if res == "ok" else "Close Atlas and restore the newest backup of assistant.db."))
    except (sqlite3.Error, OSError) as exc:
        rows.append(_row("Database", BAD, f"Couldn't check the database: {exc}.", "Restart Atlas."))
    return rows


def _browser_dirs() -> list[Path]:
    env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if env and env != "0":
        return [Path(env)]
    if sys.platform == "win32":
        return [Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright"]
    if sys.platform == "darwin":
        return [Path.home() / "Library" / "Caches" / "ms-playwright"]
    return [Path.home() / ".cache" / "ms-playwright", Path("/opt/pw-browsers")]


def check_browser(settings: Any) -> list[dict[str, str]]:
    if not getattr(settings, "browser_automation", True):
        return [_row("Atlas's browser", WARN, "Switched off in settings, so web tasks and flight search can't run.")]
    found = [d for base in _browser_dirs() if base.is_dir() for d in base.iterdir() if d.name.startswith("chromium")]
    if found:
        return [_row("Atlas's browser", OK, f"Chromium is installed ({found[0].name}).")]
    return [_row("Atlas's browser", BAD, "The browser Atlas drives isn't installed, so web tasks and flight search can't run.",
                 "Run: python -m playwright install chromium (the installer normally does this).")]


def check_safety(engine: Any) -> list[dict[str, str]]:
    rows = []
    try:
        v = engine.audit.verify()
        good = bool(v.get("ok"))
        rows.append(_row("Audit log", OK if good else BAD, f"Hash chain {'intact' if good else 'BROKEN at entry ' + str(v.get('broken_at'))} "
                         f"({v.get('checked', 0)} entries checked).",
                         "" if good else "Someone or something changed the activity log. Keep a copy and tell the developer."))
    except Exception as exc:  # noqa: BLE001 - a failed check is reported, not hidden
        rows.append(_row("Audit log", WARN, f"Couldn't verify: {exc}."))
    st = engine.privacy_status()
    if st["on"]:
        rows.append(_row("Privacy Mode", WARN if not st["local_brain"] else OK, "On: " + ", ".join(st["paused"]) + " paused. " + st["note"],
                         "Turn it off in Settings when you're done." if not st["local_brain"] else ""))
    if engine.estop.active:
        rows.append(_row("Emergency stop", WARN, "Engaged: Atlas won't act until it is released.", "Release it on the HUD."))
    return rows


async def run_all(engine: Any, network: bool = False) -> dict[str, Any]:
    s = engine.s
    rows = check_brains(s, engine.router)
    rows += await check_local_brain(s)
    rows += check_storage(s, Path(s.db_path))
    rows += check_browser(s)
    rows += check_safety(engine)
    if network and "network_check" in engine.tools:
        r = await engine.tools["network_check"].run({})
        rows.append(_row("Internet and brain addresses", OK if r.ok else BAD, r.output.splitlines()[0] if r.output else ""))
    worst = BAD if any(r["state"] == BAD for r in rows) else WARN if any(r["state"] == WARN for r in rows) else OK
    return {"overall": worst, "checks": rows, "at": time.time()}


def describe(report: dict[str, Any]) -> str:
    mark = {OK: "OK", WARN: "WARNING", BAD: "PROBLEM"}
    lines = [f"Self-check: {mark[report['overall']]}"]
    for r in report["checks"]:
        lines.append(f"- {mark[r['state']]}: {r['check']}: {r['detail']}" + (f" Fix: {r['fix']}" if r["fix"] else ""))
    return "\n".join(lines)


def export_text(report: dict[str, Any], log_path: Path, redact: Any, lines: int = 300) -> str:
    """A diagnostics file: the self-check plus the end of atlas.log, with keys and personal details removed."""
    from .privacy import redact as private

    out = [describe(report), "", f"--- last {lines} lines of atlas.log ---"]
    try:
        out += log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
    except OSError:
        out.append("(no log file)")
    text = redact("\n".join(out))
    text, _ = private(text)
    return text
