"""Write THIRD-PARTY-LICENSES.txt for the Windows package: the licence of every Python package bundled into Atlas,
found by following atlas-assistant's dependencies, plus Python's own licence. MIT, BSD, Apache and the PSF licence all
require their notices to travel with the program. Run before PyInstaller:

    python packaging/collect_licenses.py build/licenses/THIRD-PARTY-LICENSES.txt
"""

from __future__ import annotations

import re
import sys
from importlib import metadata
from pathlib import Path

LICENSE_NAMES = re.compile(r"(^|/)(LICEN[CS]E|COPYING|NOTICE|AUTHORS)[^/]*$", re.I)


def runtime_packages(root: str = "atlas-assistant") -> list[metadata.Distribution]:
    seen: dict[str, metadata.Distribution] = {}
    todo = [root]
    while todo:
        name = re.split(r"[\s;<>=!~\[(]", todo.pop(), maxsplit=1)[0].strip().lower().replace("_", "-")
        if not name or name in seen:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        seen[name] = dist
        for req in dist.requires or []:
            if "extra ==" in req:
                continue  # optional extras are not installed into the app
            marker = req.split(";", 1)[1] if ";" in req else ""
            if "sys_platform" in marker and sys.platform not in marker and "!=" not in marker:
                continue
            todo.append(req)
    seen.pop(root, None)
    return sorted(seen.values(), key=lambda d: d.metadata["Name"].lower())


def licence_text(dist: metadata.Distribution) -> str:
    texts = []
    for f in dist.files or []:
        if LICENSE_NAMES.search(str(f)):
            try:
                texts.append(f"--- {Path(str(f)).name} ---\n" + Path(dist.locate_file(f)).read_text(encoding="utf-8", errors="replace").strip())
            except OSError:
                continue
    if texts:
        return "\n\n".join(texts)
    m = dist.metadata
    return m.get("License-Expression") or m.get("License") or "(no licence text shipped; see the project's homepage)"


def python_licence() -> str:
    for p in (Path(sys.base_prefix) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE",
              Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "LICENSE.txt"):
        if p.exists():
            return p.read_text(encoding="utf-8", errors="replace").strip()
    return "Python is distributed under the PSF License Agreement: https://docs.python.org/3/license.html"


def main(out: str) -> None:
    parts = ["Atlas includes the following third-party software. Each part is under its own licence, reproduced below.",
             f"\n{'=' * 78}\nPython {sys.version.split()[0]}\n{'=' * 78}\n{python_licence()}"]
    for d in runtime_packages():
        m = d.metadata
        parts.append(f"\n{'=' * 78}\n{m['Name']} {d.version}  {m.get('Home-page') or ''}\n{'=' * 78}\n{licence_text(d)}")
    try:  # PyInstaller's bootloader is inside Atlas.exe (GPL-2.0 with an exception that allows this; notice kept)
        pyi = metadata.distribution("pyinstaller")
        parts.append(f"\n{'=' * 78}\nPyInstaller {pyi.version} (bootloader)\n{'=' * 78}\n{licence_text(pyi)}")
    except metadata.PackageNotFoundError:
        pass
    for extra in sorted((Path(__file__).resolve().parents[1] / "licenses").glob("*.txt")):
        parts.append(f"\n{'=' * 78}\n{extra.stem} (adapted into Atlas's talk styles)\n{'=' * 78}\n"
                     + extra.read_text(encoding="utf-8").strip())
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(f"wrote {out}: {len(runtime_packages())} packages")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "build/licenses/THIRD-PARTY-LICENSES.txt")
