"""Version everything, roll back anything: every change to how Atlas is set up (settings, workflows, triggers, MCP
servers, trusted lookups, writing style, watches) is kept as a numbered version, and a version is marked good when the
self-test passes with it. One press goes back to any version, or to the last good one; what is there now is kept as a
version first, so going back can itself be undone.

Your own files have their own versions (undo), and the program itself goes back with the updater's rollback.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Any

from .tools import ToolError

SETUP = ["settings.json", "workflows.json", "triggers.json", "mcp_servers.json", "trust.json", "style.json",
         "watches.json"]
KEEP = 50
WATCHED = ("settings.", "workflow", "trigger", "mcp.", "trust.", "style.", "watch.", "sync.taken", "data.imported")


class Versions:
    def __init__(self, data: Path):
        self.data, self.root = data, data / "setup_versions"

    def _fingerprint(self) -> str:
        h = hashlib.sha256()
        for name in SETUP:
            p = self.data / name
            h.update(name.encode() + b"\0" + (p.read_bytes() if p.is_file() else b"-") + b"\0")
        return h.hexdigest()

    def all(self) -> list[dict[str, Any]]:
        out = []
        for d in self.root.glob("*") if self.root.is_dir() else []:
            try:
                out.append(json.loads((d / "version.json").read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return sorted(out, key=lambda v: v["n"], reverse=True)

    def snapshot(self, reason: str) -> dict[str, Any] | None:
        """Keep the setup as a new version, if it changed since the last one."""
        fp = self._fingerprint()
        versions = self.all()
        if versions and versions[0]["fingerprint"] == fp:
            return None
        n = (versions[0]["n"] + 1) if versions else 1
        d = self.root / f"{n:05d}"
        d.mkdir(parents=True, exist_ok=True)
        for name in SETUP:
            if (self.data / name).is_file():
                shutil.copy2(self.data / name, d / name)
        v = {"n": n, "at": time.time(), "reason": reason[:120], "fingerprint": fp, "good": False}
        (d / "version.json").write_text(json.dumps(v), encoding="utf-8")
        for old in versions[KEEP - 1:]:  # the newest 50; good ones are kept a while longer
            if not old.get("good") or len([x for x in versions if x.get("good")]) > 5:
                shutil.rmtree(self.root / f"{old['n']:05d}", ignore_errors=True)
        return v

    def mark_good(self) -> dict[str, Any] | None:
        """The self-test passed with the setup as it is now."""
        self.snapshot("the self-test passed")
        versions = self.all()
        if not versions:
            return None
        v = versions[0]
        v["good"] = True
        (self.root / f"{v['n']:05d}" / "version.json").write_text(json.dumps(v), encoding="utf-8")
        return v

    def restore(self, n: int | None = None) -> dict[str, Any]:
        """Go back to version n, or to the last good one. What is there now is kept as a version first."""
        versions = self.all()
        target = next((v for v in versions if (v["n"] == n if n is not None else v.get("good"))), None)
        if target is None:
            raise ToolError("There is no such version." if n is not None else
                            "No setup has passed the self-test yet, so there is no good version to go back to.")
        self.snapshot(f"before going back to version {target['n']}")
        d = self.root / f"{target['n']:05d}"
        for name in SETUP:
            src, dst = d / name, self.data / name
            if src.is_file():
                shutil.copy2(src, dst)
            elif dst.is_file():
                dst.unlink()  # it did not exist then
        return target
