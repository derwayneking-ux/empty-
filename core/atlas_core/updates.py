"""Updates: Atlas checks a small manifest (latest.json) and, when the user says so, installs the new version.

The manifest comes from ATLAS_UPDATE_URL (an https link the release workflow publishes next to the
installer). The installer is downloaded over https and must match the manifest's SHA-256 before it runs.
Nothing is downloaded or installed until the user presses "Install update"."""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

from . import __version__


class UpdateError(RuntimeError):
    pass


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", (v or "").split("+")[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def newer(candidate: str, current: str = __version__) -> bool:
    return parse_version(candidate) > parse_version(current)


def validate_manifest(m: Any) -> dict[str, Any]:
    if not isinstance(m, dict):
        raise UpdateError("The update manifest is not a JSON object.")
    version, url, sha = str(m.get("version", "")), str(m.get("url", "")), str(m.get("sha256", "")).lower()
    if not re.fullmatch(r"\d+(\.\d+){1,3}", version):
        raise UpdateError("The update manifest has no valid version.")
    if not url.startswith("https://"):
        raise UpdateError("The update download must be an https:// link.")
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise UpdateError("The update manifest has no valid SHA-256.")
    return {"version": version, "url": url, "sha256": sha, "notes": str(m.get("notes", ""))[:2000]}


async def check(manifest_url: str | None, *, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    base = {"current": __version__, "configured": bool(manifest_url), "available": False}
    if not manifest_url:
        return base | {"reason": "No update link is set up yet. Updates need a public download page for Atlas."}
    if not manifest_url.startswith("https://"):
        return base | {"reason": "The update link must start with https://."}
    try:
        if client is not None:
            r = await client.get(manifest_url, timeout=15)
        else:
            async with httpx.AsyncClient(timeout=15, follow_redirects=True) as c:
                r = await c.get(manifest_url)
        r.raise_for_status()
        m = validate_manifest(r.json())
    except (httpx.HTTPError, ValueError) as exc:
        return base | {"reason": f"Could not read the update manifest ({str(exc)[:120]})."}
    except UpdateError as exc:
        return base | {"reason": str(exc)}
    return base | {"available": newer(m["version"]), "latest": m["version"], "notes": m["notes"], "manifest": m}


async def download(m: dict[str, Any], dest: Path, *, client: httpx.AsyncClient | None = None) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"Atlas-Setup-{m['version']}.exe"
    h = hashlib.sha256()
    own = client is None
    c = client or httpx.AsyncClient(timeout=120, follow_redirects=True)
    try:
        async with c.stream("GET", m["url"]) as r:
            r.raise_for_status()
            with open(out, "wb") as f:
                async for chunk in r.aiter_bytes():
                    h.update(chunk)
                    f.write(chunk)
    except httpx.HTTPError as exc:
        out.unlink(missing_ok=True)
        raise UpdateError(f"The download failed ({str(exc)[:120]}).") from exc
    finally:
        if own:
            await c.aclose()
    if h.hexdigest() != m["sha256"]:
        out.unlink(missing_ok=True)
        raise UpdateError("The downloaded installer does not match the manifest, so it was deleted and not run.")
    return out


def can_install() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def run_installer(path: Path) -> None:
    """Start the installer silently. It closes Atlas, replaces the files and starts Atlas again."""
    if not can_install():
        raise UpdateError("Updates install only in the installed Windows app.")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                     creationflags=flags, close_fds=True)
