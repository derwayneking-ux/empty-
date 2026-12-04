#!/usr/bin/env python3
"""Fetch the projects that were combined into Atlas into third_party/src/ (git-ignored).

Atlas itself does not need any of this to build or run: everything it uses from these projects is already in the
repository (see sources.json, "vendored"). This script gets you the full upstream projects, for example to put the
Unreal plugins into your Unreal project, read the SFML book chapters or add a Unity framework to a game.

  python third_party/install.py                 # clone every project from GitHub (pinned commits where known)
  python third_party/install.py --only caveman,superpowers
  python third_party/install.py --from-zips ~/Downloads   # unpack the zips you uploaded, checking each sha256
  python third_party/install.py --list

Zips are unpacked safely: absolute paths, '..' and links inside an archive are refused.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent


def load_sources() -> list[dict]:
    return json.loads((HERE / "sources.json").read_text(encoding="utf-8"))["sources"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def safe_extract(archive: Path, dest: Path) -> int:
    """Unpack a zip into dest, refusing any member that would land outside it or is a link. Returns the file count."""
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    count = 0
    with zipfile.ZipFile(archive) as z:
        plan = []
        for info in z.infolist():  # check every member before writing anything
            name = PurePosixPath(info.filename.replace("\\", "/"))
            if name.is_absolute() or ".." in name.parts or (name.parts and name.parts[0].endswith(":")):
                raise ValueError(f"{archive.name}: unsafe path in archive: {info.filename!r}")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError(f"{archive.name}: links are not allowed in the archive: {info.filename!r}")
            target = (root / Path(*name.parts)).resolve()
            if root != target and root not in target.parents:
                raise ValueError(f"{archive.name}: unsafe path in archive: {info.filename!r}")
            plan.append((info, target))
        for info, target in plan:
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
            count += 1
    return count


def find_zip(folder: Path, file_name: str) -> Path | None:
    """The uploaded copies carry a short prefix (for example 842574d1-Atlas-...zip), so match on the ending."""
    exact = folder / file_name
    if exact.is_file():
        return exact
    for p in sorted(folder.iterdir()):
        if p.is_file() and p.name.endswith("-" + file_name):
            return p
    return None


def git(*args: str, cwd: Path | None = None) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return out.stdout.strip()


def clone(src: dict, dest: Path) -> str:
    if dest.exists():
        shutil.rmtree(dest)
    url, ref, commit = src["upstream"], src.get("ref"), src.get("commit")
    if commit:
        git("clone", "--filter=blob:none", "--no-checkout", url, str(dest))
        git("checkout", "--quiet", commit, cwd=dest)
    else:
        git("clone", "--depth", "1", *(["--branch", ref] if ref else []), url, str(dest))
    return git("rev-parse", "HEAD", cwd=dest)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", type=Path, default=HERE / "src", help="where to put the projects (default third_party/src)")
    ap.add_argument("--from-zips", type=Path, help="a folder with the original zips; unpack those instead of cloning")
    ap.add_argument("--only", default="", help="comma-separated source ids (see --list)")
    ap.add_argument("--list", action="store_true", help="list the sources and exit")
    a = ap.parse_args(argv)

    sources = load_sources()
    if a.list:
        for s in sources:
            print(f"{s['id']:32} {s['license']:22} {s['how']:10} {s.get('upstream') or '(your own app)'}")
        return 0
    wanted = {x.strip() for x in a.only.split(",") if x.strip()}
    unknown = wanted - {s["id"] for s in sources}
    if unknown:
        print(f"Unknown source id(s): {', '.join(sorted(unknown))}. Use --list.", file=sys.stderr)
        return 2

    a.dest.mkdir(parents=True, exist_ok=True)
    record_path = a.dest / "INSTALLED.json"
    record = json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else {}
    failures = 0
    for s in sources:
        if wanted and s["id"] not in wanted:
            continue
        target = a.dest / s["id"]
        try:
            if a.from_zips:
                arc = s.get("archive")
                if not arc:
                    print(f"- {s['id']}: no uploaded zip for this one; run without --from-zips to clone it")
                    continue
                z = find_zip(a.from_zips, arc["file"])
                if z is None:
                    print(f"- {s['id']}: {arc['file']} not found in {a.from_zips}")
                    failures += 1
                    continue
                digest = sha256(z)
                if digest != arc["sha256"]:
                    print(f"- {s['id']}: {z.name} does not match the recorded sha256 ({digest[:12]}... != {arc['sha256'][:12]}...); skipped")
                    failures += 1
                    continue
                if target.exists():
                    shutil.rmtree(target)
                n = safe_extract(z, target)
                record[s["id"]] = {"from": z.name, "sha256": digest}
                print(f"+ {s['id']}: unpacked {n} files from {z.name} (sha256 ok)")
            else:
                if not s.get("upstream"):
                    print(f"- {s['id']}: your own app, nothing to clone (use --from-zips to unpack your zip)")
                    continue
                head = clone(s, target)
                pinned = s.get("commit")
                record[s["id"]] = {"from": s["upstream"], "commit": head}
                note = "pinned" if pinned and head == pinned else "latest on " + (s.get("ref") or "default branch")
                print(f"+ {s['id']}: {s['upstream']} at {head[:12]} ({note})")
        except (OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
            detail = exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else str(exc)
            print(f"! {s['id']}: {detail}", file=sys.stderr)
            failures += 1
    record_path.write_text(json.dumps(record, indent=1), encoding="utf-8")
    print(f"Done. {len(record)} project(s) recorded in {record_path}." + (f" {failures} problem(s) above." if failures else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
