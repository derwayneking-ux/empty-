"""Checking for a newer Atlas, only when you press the button: it asks GitHub for the latest published release and
tells you whether it is newer, what changed and where to get it. Nothing is downloaded or installed by itself; you
run the new installer yourself (your files, memory and settings stay, and the installer replaces only the program).
"""

from __future__ import annotations

import os
import re

import httpx

from . import __version__
from .tools import ToolError

REPO = "derwayneking-ux/empty-"  # where Atlas's releases are published


def version_tuple(v: str) -> tuple[int, ...]:
    """'v1.2.10' -> (1, 2, 10); anything after the numbers (a '-beta', say) is ignored."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", v or "")
    if not m:
        return ()
    nums = [int(x) for x in m.group(1).split(".")]
    while len(nums) > 1 and nums[-1] == 0:
        nums.pop()
    return tuple(nums)


async def release(tag: str = "latest", client: httpx.AsyncClient | None = None) -> dict | None:
    """A published release as GitHub lists it ("latest", or a tag such as v1.0.0); None when there is none."""
    repo = os.environ.get("ATLAS_UPDATE_REPO", REPO)
    path = "latest" if tag == "latest" else f"tags/{tag}"
    own = client is None
    client = client or httpx.AsyncClient(timeout=15.0, follow_redirects=True,
                                         headers={"User-Agent": f"Atlas/{__version__}", "Accept": "application/vnd.github+json"})
    try:
        r = await client.get(f"https://api.github.com/repos/{repo}/releases/{path}")
    except httpx.HTTPError as exc:
        raise ToolError("Could not reach GitHub. Check the internet connection and try again.") from exc
    finally:
        if own:
            await client.aclose()
    return r.json() if r.status_code == 200 else None


async def check(current: str = __version__, client: httpx.AsyncClient | None = None) -> dict:
    repo = os.environ.get("ATLAS_UPDATE_REPO", REPO)
    url = os.environ.get("ATLAS_UPDATE_URL", f"https://api.github.com/repos/{repo}/releases/latest")
    own = client is None
    client = client or httpx.AsyncClient(timeout=15.0, follow_redirects=True,
                                         headers={"User-Agent": f"Atlas/{current}", "Accept": "application/vnd.github+json"})
    try:
        r = await client.get(url)
    except httpx.HTTPError as exc:
        raise ToolError("Could not reach GitHub to check for updates. Check the internet connection and try again.") from exc
    finally:
        if own:
            await client.aclose()
    if r.status_code == 404:
        return {"current": current, "latest": None, "newer": False,
                "message": f"You have Atlas {current}. No newer version has been published yet."}
    if r.status_code != 200:
        raise ToolError(f"GitHub did not answer the update check (status {r.status_code}). Try again later.")
    d = r.json()
    latest = str(d.get("tag_name") or d.get("name") or "").strip()
    newer = version_tuple(latest) > version_tuple(current)
    installer = next((a.get("browser_download_url") for a in d.get("assets") or []
                      if str(a.get("name", "")).lower().endswith(".exe")), None)
    page = d.get("html_url") if str(d.get("html_url", "")).startswith("https://github.com/") else None
    if installer and not str(installer).startswith("https://github.com/"):
        installer = None  # only ever point to GitHub itself
    return {
        "current": current, "latest": latest.lstrip("v"), "newer": newer, "page": page, "installer": installer,
        "published": str(d.get("published_at") or "")[:10], "notes": str(d.get("body") or "")[:1500],
        "message": (f"Atlas {latest.lstrip('v')} is out (you have {current}). Download the installer and run it; "
                    "your files, memory and settings stay." if newer else f"You have the latest Atlas ({current})."),
    }
