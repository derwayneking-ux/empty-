# atlas-cli.exe: a small console helper next to Atlas.exe. It runs Atlas.exe for the command (`atlas-cli mcp list`,
# `--version`, `--stop`, `--repair`) and shows what it printed, so the program itself is installed only once.
import os
import subprocess
import sys
import tempfile


def main() -> int:
    here = os.path.dirname(sys.executable)
    atlas = os.path.join(here, "Atlas.exe" if os.name == "nt" else "Atlas")
    args = sys.argv[1:]
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "out.txt")
        if args[:2] == ["mcp", "import"] and args[2:3] == ["-"]:  # a config piped in: hand it over as a file
            src = os.path.join(tmp, "in.json")
            with open(src, "w", encoding="utf-8") as f:
                f.write(sys.stdin.read())
            args = args[:2] + [src] + args[3:]
        code = subprocess.run([atlas, *args], env={**os.environ, "ATLAS_CLI_OUT": out}).returncode
        if os.path.exists(out):
            with open(out, encoding="utf-8", errors="replace") as f:
                sys.stdout.write(f.read())
            sys.stdout.flush()
        return code


if __name__ == "__main__":
    sys.exit(main())
