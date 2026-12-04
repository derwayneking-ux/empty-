"""Safe-keeping: nothing Atlas deletes or overwrites is lost straight away.

- A file or folder Atlas deletes is moved here instead, and can be put back with `fs_restore`.
- Before Atlas overwrites a file, the old contents are copied here as an earlier version.

Items are kept for 30 days and up to 2 GB in all (the oldest go first). The folder lives inside Atlas's private data
folder, which the file tools can't read, so a kept copy can only come back through a restore.
"""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

KEEP_DAYS = 30
MAX_BYTES = 2 * 1024 ** 3


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    total = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            continue
    return total


class SafeKeep:
    def __init__(self, root: Path, keep_days: float = KEEP_DAYS, max_bytes: int = MAX_BYTES):
        self.root = root
        self.keep_days = keep_days
        self.max_bytes = max_bytes
        self._lock = threading.Lock()

    # ----------------------------------------------------------------- index
    def _index_path(self) -> Path:
        return self.root / "index.json"

    def _load(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self._index_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict[str, Any]]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self._index_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(items, indent=1), encoding="utf-8")
        tmp.replace(self._index_path())

    # ----------------------------------------------------------------- keeping
    def _store(self, src: Path, kind: str, move: bool, note: str = "") -> dict[str, Any]:
        src = src.resolve()
        item_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        dest = self.root / item_id / src.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        size = _size(src)
        if move:
            shutil.move(str(src), str(dest))
        elif src.is_dir():
            shutil.copytree(src, dest)
        else:
            shutil.copy2(src, dest)
        item = {"id": item_id, "kind": kind, "original": str(src), "name": src.name, "folder": src.is_dir() if src.exists() else dest.is_dir(),
                "bytes": size, "kept_at": time.time(), "note": note}
        with self._lock:
            items = self._load()
            items.append(item)
            self._save(self._prune(items, keep=item_id))
        return item

    def trash(self, path: Path, note: str = "") -> dict[str, Any]:
        """Move a file or folder here instead of deleting it."""
        return self._store(path, "deleted", move=True, note=note)

    def keep_version(self, path: Path, note: str = "") -> dict[str, Any] | None:
        """Copy a file's current contents here before it is overwritten."""
        if not path.is_file():
            return None
        return self._store(path, "version", move=False, note=note)

    def _prune(self, items: list[dict[str, Any]], keep: str | None = None) -> list[dict[str, Any]]:
        cutoff = time.time() - self.keep_days * 86400
        items = sorted(items, key=lambda i: i["kept_at"])
        total = sum(i["bytes"] for i in items)
        out = []
        for i in items:
            too_old = i["kept_at"] < cutoff
            too_big = total > self.max_bytes
            if i["id"] != keep and (too_old or too_big):
                shutil.rmtree(self.root / i["id"], ignore_errors=True)
                total -= i["bytes"]
                continue
            out.append(i)
        return out

    # ----------------------------------------------------------------- looking and restoring
    def list(self, path: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        items = self._load()
        if path:
            want = Path(path).expanduser().resolve()
            items = [i for i in items if Path(i["original"]).is_relative_to(want) or i["name"].lower() == want.name.lower()]
        return sorted(items, key=lambda i: -i["kept_at"])[:limit]

    def get(self, item_id: str) -> dict[str, Any] | None:
        return next((i for i in self._load() if i["id"] == item_id), None)

    def restore(self, item_id: str, overwrite: bool = False) -> dict[str, Any]:
        """Put a kept item back where it came from. Returns {"item", "to", "replaced"}.

        If something is already at that place, nothing happens unless overwrite is set, and then the thing being
        replaced is itself kept first, so a restore can be undone too."""
        item = self.get(item_id)
        if item is None:
            raise KeyError(item_id)
        src = self.root / item_id / item["name"]
        if not src.exists():
            raise FileNotFoundError(str(src))
        dest = Path(item["original"])
        replaced = None
        if dest.exists():
            if not overwrite:
                raise FileExistsError(str(dest))
            replaced = self._store(dest, "deleted" if dest.is_dir() else "version", move=True, note=f"replaced by restoring {item_id}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if item["kind"] == "deleted":
            shutil.move(str(src), str(dest))
            with self._lock:
                self._save([i for i in self._load() if i["id"] != item_id])
                shutil.rmtree(self.root / item_id, ignore_errors=True)
        else:  # a version stays available after it is restored
            shutil.copytree(src, dest) if src.is_dir() else shutil.copy2(src, dest)
        return {"item": item, "to": str(dest), "replaced": replaced}
