"""Handy jobs: unit and currency conversions, tidying the Downloads folder, clearing old temporary files.

The two file jobs always show a preview first (exactly which files move or go, and how much space), and only
change anything when you approve the same job with apply=true. Moves never overwrite: a clash gets a new name.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

from ..security import Risk
from . import Tool, ToolError, ToolResult, _obj

# Unit conversions: everything to a base unit per dimension.
UNITS: dict[str, tuple[str, float]] = {
    "mm": ("length", 0.001), "cm": ("length", 0.01), "m": ("length", 1.0), "km": ("length", 1000.0),
    "in": ("length", 0.0254), "inch": ("length", 0.0254), "inches": ("length", 0.0254), "ft": ("length", 0.3048), "feet": ("length", 0.3048),
    "foot": ("length", 0.3048), "yd": ("length", 0.9144), "mi": ("length", 1609.344), "mile": ("length", 1609.344), "miles": ("length", 1609.344),
    "g": ("mass", 0.001), "kg": ("mass", 1.0), "lb": ("mass", 0.45359237), "lbs": ("mass", 0.45359237), "oz": ("mass", 0.028349523125),
    "ml": ("volume", 0.001), "l": ("volume", 1.0), "litre": ("volume", 1.0), "liter": ("volume", 1.0), "gal": ("volume", 3.785411784),
    "gallon": ("volume", 3.785411784), "cup": ("volume", 0.2365882365), "tbsp": ("volume", 0.01478676478125), "tsp": ("volume", 0.00492892159375),
    "kmh": ("speed", 1 / 3.6), "km/h": ("speed", 1 / 3.6), "mph": ("speed", 0.44704), "m/s": ("speed", 1.0),
    "kb": ("data", 1e3), "mb": ("data", 1e6), "gb": ("data", 1e9), "tb": ("data", 1e12),
}
TEMPS = {"c", "f", "k", "celsius", "fahrenheit", "kelvin"}

KINDS = {
    "Pictures": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".bmp", ".svg"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".md"},
    "Music": {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"},
    "Videos": {".mp4", ".mov", ".mkv", ".avi", ".webm"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Installers": {".exe", ".msi", ".msix", ".appx"},
}
PARTIAL = {".crdownload", ".part", ".tmp", ".download"}  # downloads still in progress are left alone


def _temp_c(v: float, unit: str) -> float:
    u = unit[0]
    return v if u == "c" else (v - 32) * 5 / 9 if u == "f" else v - 273.15


def _from_c(v: float, unit: str) -> float:
    u = unit[0]
    return v if u == "c" else v * 9 / 5 + 32 if u == "f" else v + 273.15


def convert_units(value: float, src: str, dst: str) -> float:
    a, b = src.strip().lower(), dst.strip().lower()
    if a in TEMPS and b in TEMPS:
        return _from_c(_temp_c(value, a), b)
    if a not in UNITS or b not in UNITS:
        raise ToolError(f"I can't convert {src} to {dst}.")
    (da, fa), (db, fb) = UNITS[a], UNITS[b]
    if da != db:
        raise ToolError(f"{src} is a {da} and {dst} is a {db}; they don't convert.")
    return value * fa / fb


def _size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def _free_name(dest: Path) -> Path:
    if not dest.exists():
        return dest
    for i in range(2, 1000):
        cand = dest.with_name(f"{dest.stem} ({i}){dest.suffix}")
        if not cand.exists():
            return cand
    raise ToolError(f"Too many files called {dest.name}.")


def plan_tidy(folder: Path, older_than_days: float = 0, now: float | None = None) -> list[dict[str, Any]]:
    now = now or time.time()
    moves = []
    for p in sorted(folder.iterdir()):
        if not p.is_file() or p.name.startswith(".") or p.suffix.lower() in PARTIAL:
            continue
        if older_than_days and now - p.stat().st_mtime < older_than_days * 86400:
            continue
        kind = next((k for k, exts in KINDS.items() if p.suffix.lower() in exts), "Other")
        moves.append({"from": str(p), "to": str(folder / kind / p.name), "kind": kind, "bytes": p.stat().st_size})
    return moves


def plan_cleanup(folder: Path, older_than_days: float = 2, now: float | None = None, limit: int = 5000) -> list[dict[str, Any]]:
    now = now or time.time()
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith("atlas")]  # never Atlas's own temporary files
        for f in files:
            p = Path(root) / f
            try:
                st = p.stat()
            except OSError:
                continue
            if now - st.st_mtime >= older_than_days * 86400:
                out.append({"path": str(p), "bytes": st.st_size})
            if len(out) >= limit:
                return out
    return out


class Handy:
    def __init__(self, downloads: Path | None = None, temp: Path | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.downloads = downloads or Path.home() / "Downloads"
        self.temp = temp or Path(tempfile.gettempdir())
        self.transport = transport

    async def rate(self, src: str, dst: str) -> tuple[float, str]:
        """Exchange rate from open.er-api.com (free, no key, updated daily)."""
        async with httpx.AsyncClient(timeout=10, transport=self.transport) as c:
            r = await c.get(f"https://open.er-api.com/v6/latest/{src.upper()}")
            r.raise_for_status()
            data = r.json()
        if data.get("result") != "success" or dst.upper() not in (data.get("rates") or {}):
            raise ToolError(f"No exchange rate for {src.upper()} to {dst.upper()}.")
        return float(data["rates"][dst.upper()]), str(data.get("time_last_update_utc") or "")


def build_handy_tools(h: Handy) -> dict[str, Tool]:
    s, n, b = {"type": "string"}, {"type": "number"}, {"type": "boolean"}

    async def convert(a: dict[str, Any]) -> ToolResult:
        v, src, dst = float(a.get("value") or 0), str(a.get("from") or ""), str(a.get("to") or "")
        if len(src) == 3 and len(dst) == 3 and src.isalpha() and dst.isalpha() and src.lower() not in UNITS and dst.lower() not in UNITS:
            try:
                rate, when = await h.rate(src, dst)
            except httpx.HTTPError as exc:
                raise ToolError(f"The exchange-rate service didn't answer ({type(exc).__name__}). Don't guess a rate.") from exc
            return ToolResult(True, f"{v:,.2f} {src.upper()} = {v * rate:,.2f} {dst.upper()} (rate {rate:.4f}, open.er-api.com, updated {when}; "
                                    "banks charge a little more).", {"rate": rate, "result": v * rate})
        r = convert_units(v, src, dst)
        return ToolResult(True, f"{v:g} {src} = {r:,.4g} {dst}.", {"result": r})

    async def tidy(a: dict[str, Any]) -> ToolResult:
        folder = h.downloads
        if not folder.is_dir():
            raise ToolError(f"{folder} does not exist.")
        moves = plan_tidy(folder, float(a.get("older_than_days") or 0))
        if not moves:
            return ToolResult(True, "Downloads is already tidy: no loose files to sort.", {"moves": []})
        counts: dict[str, int] = {}
        for m in moves:
            counts[m["kind"]] = counts.get(m["kind"], 0) + 1
        summary = ", ".join(f"{v} into {k}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]))
        if not a.get("apply"):
            sample = "\n".join(f"- {Path(m['from']).name} -> {m['kind']}/" for m in moves[:15])
            return ToolResult(True, f"PREVIEW, nothing moved yet. {len(moves)} files would go: {summary}.\n{sample}"
                                    f"{chr(10) + '...' if len(moves) > 15 else ''}\nTo do it, call tidy_downloads again with apply=true "
                                    "(the user will be asked to approve).", {"moves": moves, "preview": True})
        done = 0
        for m in moves:
            src, dest = Path(m["from"]), _free_name(Path(m["to"]))
            if not src.exists():
                continue
            dest.parent.mkdir(exist_ok=True)
            shutil.move(str(src), str(dest))
            done += 1
        return ToolResult(True, f"Moved {done} files in Downloads: {summary}. Nothing was deleted.", {"moved": done, "verified": done == len(moves)})

    async def cleanup(a: dict[str, Any]) -> ToolResult:
        files = plan_cleanup(h.temp, float(a.get("older_than_days") or 2))
        total = sum(f["bytes"] for f in files)
        if not files:
            return ToolResult(True, "No old temporary files to clear.", {"files": 0})
        if not a.get("apply"):
            return ToolResult(True, f"PREVIEW, nothing deleted yet. {len(files)} temporary files older than "
                                    f"{a.get('older_than_days') or 2} days in {h.temp}, {_size(total)} in all. To clear them, call "
                                    "cleanup_temp_files again with apply=true (the user will be asked to approve).",
                              {"files": len(files), "bytes": total, "preview": True})
        freed, gone, busy = 0, 0, 0
        for f in files:
            try:
                os.remove(f["path"])
                freed += f["bytes"]
                gone += 1
            except OSError:
                busy += 1  # in use by a running program: left alone
        return ToolResult(True, f"Cleared {gone} temporary files, freeing {_size(freed)}." + (f" {busy} were in use and were left." if busy else ""),
                          {"deleted": gone, "freed": freed, "skipped": busy})

    return {
        "convert": Tool("convert", "Convert units (km to miles, F to C, cups to ml, GB to MB) or currencies with 3-letter codes (USD to TTD, live daily rate).",
                        _obj({"value": n, "from": s, "to": s}, ["value", "from", "to"]), lambda a: Risk.READ, convert, "everyday"),
        "tidy_downloads": Tool("tidy_downloads", "Sort loose files in Downloads into Pictures, Documents, Music, Videos, Archives, Installers and Other "
                               "folders. Always call first without apply to show the preview; apply=true does the moves. Never deletes.",
                               _obj({"apply": b, "older_than_days": n}, []), lambda a: Risk.DESTRUCTIVE if a.get("apply") else Risk.READ, tidy, "files"),
        "cleanup_temp_files": Tool("cleanup_temp_files", "Free space by deleting old temporary files (default: older than 2 days). Always preview first; "
                                   "apply=true deletes.", _obj({"apply": b, "older_than_days": n}, []),
                                   lambda a: Risk.DESTRUCTIVE if a.get("apply") else Risk.READ, cleanup, "system"),
    }
