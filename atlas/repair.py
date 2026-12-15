"""Repair: `Atlas.exe --repair` (Start menu: Repair Atlas) fixes what most often stops Atlas from working, without
losing anything of yours.

- A damaged data file (settings, memory, contacts...) is put back from the newest daily backup that has a good copy;
  the damaged one is kept aside in repair/, never deleted.
- Files a crash can leave behind (the port note, the start counter that turns on safe mode) are cleared.
- The window's own browser profile, which a crash can corrupt, is set aside so a fresh one is made.
- It checks Atlas's folder can be written to.

It never touches your documents, and it never runs while Atlas is running.
"""

from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path


def _good_json(raw: bytes) -> bool:
    try:
        json.loads(raw.decode("utf-8"))
        return True
    except (UnicodeDecodeError, ValueError):
        return False


def _from_backup(backups: Path, name: str) -> bytes | None:
    """The newest good copy of a data file in the daily backups."""
    for z in sorted(backups.glob("*.zip"), reverse=True):
        try:
            with zipfile.ZipFile(z) as f:
                raw = f.read(name)
        except (KeyError, zipfile.BadZipFile, OSError):
            continue
        if _good_json(raw):
            return raw
    return None


def repair(data: Path, running: bool = False) -> list[str]:
    """Fix what can be fixed; returns one plain line per thing checked or done."""
    if running:
        return ["Atlas is running: stop it first (Start menu, Stop Atlas), then run Repair Atlas again."]
    out = []
    stamp = time.strftime("%Y%m%d-%H%M%S")
    aside = data / "repair"
    try:
        data.mkdir(parents=True, exist_ok=True)
        probe = data / f".write-test-{stamp}"
        probe.write_bytes(b"ok")
        probe.unlink()
        out.append("Atlas's folder can be written to.")
    except OSError as exc:
        return out + [f"Atlas cannot write to its folder ({data}): {exc}. Check the disk is not full and the folder "
                      "is not read-only."]
    backups = data / "backups"
    for p in sorted(data.glob("*.json")):
        raw = p.read_bytes()
        if _good_json(raw):
            continue
        aside.mkdir(exist_ok=True)
        (aside / f"{p.name}.{stamp}.damaged").write_bytes(raw)
        good = _from_backup(backups, p.name)
        if good is not None:
            p.write_bytes(good)
            out.append(f"{p.name} was damaged: put back from the newest backup (the damaged copy is in repair/).")
        else:
            p.unlink()
            out.append(f"{p.name} was damaged and no backup had it: set aside in repair/; Atlas starts that part fresh.")
    for name, why in (("port.txt", "the note of the last port"), ("starts.json", "the count of failed starts")):
        f = data / name
        if f.exists():
            f.unlink()
            out.append(f"Cleared {why}.")
    window = data / "window"
    if window.is_dir():
        aside.mkdir(exist_ok=True)
        window.rename(aside / f"window.{stamp}")
        out.append("The window's browser profile was set aside; a fresh one is made at the next start.")
    if len(out) == 1:
        out.append("Nothing was damaged.")
    out.append("Your documents, memory, keys and settings were not removed. Start Atlas again.")
    return out
