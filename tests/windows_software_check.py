"""Real check on a Windows machine: search winget, install a small program, confirm it runs.
Run by CI on a throwaway Windows runner (never on someone's own computer: it installs software)."""

import shutil
import subprocess
import sys

from atlas import software
from atlas.tools import ToolError

if not software.WINDOWS:
    sys.exit("This check runs on Windows only.")
try:
    software.winget()
except ToolError as exc:
    print(f"SKIPPED winget is not on this machine: {exc}")
    sys.exit(0)

rows = software.search("jqlang.jq")
print("search:", rows[:3])
if not any(r["id"] == "jqlang.jq" for r in rows):
    sys.exit("FAIL search did not find jqlang.jq")
print(software.install("jqlang.jq"))
print(software.install("jqlang.jq"))  # second time: already installed, not an error
for bad in ["jqlang.jq && whoami", "--source=x"]:
    try:
        software.install(bad)
        sys.exit(f"FAIL accepted {bad!r}")
    except ToolError:
        pass
exe = shutil.which("jq")
if exe:
    out = subprocess.run([exe, "-n", "1+1"], capture_output=True, text=True).stdout.strip()
    print("jq says", out)
    if out != "2":
        sys.exit("FAIL jq did not run")
else:
    print("note jq installed; it is on PATH only in a new shell")
print("WINDOWS SOFTWARE CHECK PASSED")
