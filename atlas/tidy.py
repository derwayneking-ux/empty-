"""The overnight tidy-up: housekeeping Atlas does by itself when nobody is using it.

It runs at most once a day, and only after Atlas has been idle for a while (no message, no click), so it never slows
the user down. It only touches Atlas's own data folder, never the user's files:

- the activity log, when it grows past a few megabytes: the older part moves to activity.old.log;
- half-written temporary files left by a crash;
- screenshots and camera pictures older than 30 days (they are private and big);
- saved versions of files that are gone from Atlas's folder, after 30 days;
- memories past their end date ("until Sunday"), which were already hidden, are removed for good;
- conversations older than 90 days are compressed (cold storage); they are still searched.

What it did goes in the activity log.
"""

from __future__ import annotations

import gzip
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

LOG_MAX = 5 * 1024 * 1024
LOG_KEEP_LINES = 20_000
PICTURES_DAYS = 30
VERSIONS_DAYS = 30
IDLE_SECONDS = 30 * 60
COLD_DAYS = 90
EVERY_SECONDS = 20 * 3600


def due(last_run: float, last_activity: float, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    return now - last_run >= EVERY_SECONDS and now - last_activity >= IDLE_SECONDS


def tidy(root: Path, workspace: Path, now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    done: dict[str, Any] = {}

    log = root / "activity.log"
    if log.is_file() and log.stat().st_size > LOG_MAX:
        lines = log.read_bytes().splitlines(keepends=True)  # bytes: the same on Windows (no \r added)
        size, n = 0, 0  # keep the newest lines: at most LOG_KEEP_LINES, and at most half the size limit
        for line in reversed(lines):
            size += len(line)
            if n >= LOG_KEEP_LINES or size > LOG_MAX // 2:
                break
            n += 1
        old, keep = lines[:len(lines) - n], lines[len(lines) - n:]
        (root / "activity.old.log").write_bytes(b"".join(old))
        log.write_bytes(b"".join(keep))
        done["activity_lines_moved"] = len(old)

    tmp = [p for p in root.rglob("*.tmp") if p.is_file() and now - p.stat().st_mtime > 3600]
    for p in tmp:
        p.unlink(missing_ok=True)
    if tmp:
        done["temporary_files"] = len(tmp)

    pictures = 0
    for folder in ("screenshots", "camera"):
        d = root / folder
        if d.is_dir():
            for p in d.iterdir():
                if p.is_file() and now - p.stat().st_mtime > PICTURES_DAYS * 86400:
                    p.unlink(missing_ok=True)
                    pictures += 1
    if pictures:
        done["old_pictures"] = pictures

    versions = root / "versions"
    gone = 0
    if versions.is_dir():
        for d in versions.iterdir():
            if not d.is_dir():
                continue
            original = workspace / d.name.replace("__", "/")
            newest = max((p.stat().st_mtime for p in d.iterdir() if p.is_file()), default=0)
            if not original.exists() and now - newest > VERSIONS_DAYS * 86400:
                shutil.rmtree(d, ignore_errors=True)
                gone += 1
    if gone:
        done["versions_of_removed_files"] = gone

    conv = root / "conversations"  # hot and cold: conversations older than 90 days are kept compressed
    cooled = 0
    if conv.is_dir():
        for f in conv.glob("*.json"):
            if now - f.stat().st_mtime > COLD_DAYS * 86400:
                gz = f.with_name(f.name + ".gz")
                gz.write_bytes(gzip.compress(f.read_bytes()))
                os.utime(gz, (f.stat().st_atime, f.stat().st_mtime))
                f.unlink()
                cooled += 1
    if cooled:
        done["conversations_compressed"] = cooled

    mem = root / "memory.json"
    try:
        items = json.loads(mem.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        items = None
    if isinstance(items, list):
        kept = [i for i in items if not (isinstance(i, dict) and i.get("until") and i["until"] < now)]
        if len(kept) != len(items):
            from .config import write_private

            write_private(mem, json.dumps(kept, indent=1))
            done["expired_memories"] = len(items) - len(kept)
    return done
