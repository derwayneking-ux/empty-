"""Desktop launcher used by the packaged app (Windows installer) and `atlas` command.

It loads settings from a plain `atlas.env` file in the user's data folder (created from the
template on first run), serves the bundled UI, opens it in its own app window (Edge or Chrome in
app mode, else the default browser) and runs the core on 127.0.0.1. Keys are entered on the
welcome screen and stored in that file; nothing is written into the program.

`Atlas.exe --stop` stops a running Atlas (used by the Start menu "Stop Atlas" shortcut).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

PORT = 8765


def bundle_dir() -> Path:
    """Where bundled files live: the PyInstaller folder when frozen, else the repository root."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def parse_env(text: str) -> dict[str, str]:
    """KEY=value lines; blank lines and # comments ignored; surrounding quotes removed."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if k.replace("_", "").isalnum() and v:
            out[k] = v
    return out


def settings_file() -> Path:
    base = Path(os.environ.get("ASSISTANT_DATA_DIR") or Path.home() / ".atlas").expanduser()
    return base / "atlas.env"


def load_settings(path: Path, template: Path | None) -> tuple[dict[str, str], bool]:
    """Create the settings file from the template if missing, then load it into os.environ
    without overriding variables that are already set. Returns (values, created)."""
    created = False
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(template.read_text(encoding="utf-8") if template and template.exists() else "GROQ_API_KEY=\n", encoding="utf-8")
        created = True
    values = parse_env(path.read_text(encoding="utf-8", errors="replace"))
    for k, v in values.items():
        os.environ.setdefault(k, v)
    return values, created


_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


def save_settings(path: Path, updates: dict[str, str]) -> None:
    """Set KEY=value lines in the settings file, keeping comments and other lines as they are."""
    for k, v in updates.items():
        if not _KEY_RE.match(k) or any(c in v for c in "\r\n"):
            raise ValueError(f"invalid setting {k}")
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.exists() else []
    pending = dict(updates)
    for i, raw in enumerate(lines):
        k = raw.split("=", 1)[0].strip() if "=" in raw and not raw.lstrip().startswith("#") else None
        if k in pending:
            lines[i] = f"{k}={pending.pop(k)}"
    lines += [f"{k}={v}" for k, v in pending.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if sys.platform != "win32":
        os.chmod(path, 0o600)


def _already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def _browser_candidates() -> list[str]:
    if sys.platform == "win32":
        bases = [os.environ.get(v, "") for v in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
        rel = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"]
        return [str(Path(b) / r) for r in rel for b in bases if b and (Path(b) / r).exists()]
    names = ("microsoft-edge", "google-chrome", "chromium", "chromium-browser")
    return [p for p in (shutil.which(n) for n in names) if p]


def open_window(url: str) -> str:
    """Show Atlas in its own window (Edge/Chrome app mode, no tabs or address bar), else a browser tab."""
    profile = settings_file().parent / "window"
    for exe in _browser_candidates():
        try:
            subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1440,900",
                              "--no-first-run", "--no-default-browser-check"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            return "window"
        except OSError:
            continue
    webbrowser.open(url)
    return "browser"


def stop_running(port: int = PORT) -> bool:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", data=b"{}", method="POST",
                                 headers={"content-type": "application/json", "x-atlas-client": "1"})
    try:
        with urllib.request.urlopen(req, timeout=5):
            return True
    except OSError:
        return False


def install_dir() -> Path | None:
    """The folder Atlas.exe was installed in (packaged app only)."""
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None


def stop_leftovers(folder: Path, exclude: set[int] | None = None) -> list[str]:
    """End any process still running from `folder` (Atlas.exe, the browser driver's node.exe, ...).

    Windows will not replace a file that a running program has open, so an upgrade needs every one of these gone.
    Only programs whose own file is inside the Atlas folder are touched; nothing else on the computer is."""
    import psutil

    folder = folder.resolve()
    skip = {os.getpid(), os.getppid()} | (exclude or set())  # never ourselves or whoever started us
    found: list[psutil.Process] = []
    for p in psutil.process_iter(["pid", "exe", "name"]):
        try:
            exe = p.info.get("exe")
            if p.pid in skip or not exe or not Path(exe).resolve().is_relative_to(folder):
                continue
            found.append(p)
        except (psutil.Error, OSError, ValueError):
            continue
    names = []
    for p in found:
        try:
            names.append(p.name())
            p.terminate()
        except psutil.Error:
            pass
    _gone, alive = psutil.wait_procs(found, timeout=5)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(alive, timeout=5)
    return names


def stop_and_wait(port: int = PORT, folder: Path | None = None, wait: float = 20.0) -> str:
    """Ask Atlas to quit, wait until it has really gone, then end anything left in its folder."""
    asked = stop_running(port)
    deadline = time.monotonic() + wait
    while asked and _already_running(port) and time.monotonic() < deadline:
        time.sleep(0.25)
    left = stop_leftovers(folder) if folder is not None else []
    if not asked and not left:
        return "Atlas was not running."
    msg = "Atlas stopped."
    if left:
        msg += f" Also ended {len(left)} leftover process{'es' if len(left) != 1 else ''} ({', '.join(sorted(set(left)))})."
    return msg


STOP_LIMIT = 50.0


def run_stop(limit: float = STOP_LIMIT) -> int:
    """`Atlas.exe --stop`, made safe for the installer, which waits for it with no time limit of its own.

    It always ends within `limit` seconds, and an error is written to the log instead of escaping: the packaged app has
    no console, so an escaped error would open a message box that nobody sees and the installer would wait forever."""
    def watchdog() -> None:
        time.sleep(limit)
        print(f"{time.strftime('%H:%M:%S')} --stop: still busy after {limit:.0f} s, giving up so the installer can go on.",
              flush=True)
        os._exit(3)

    threading.Thread(target=watchdog, daemon=True).start()
    t = time.monotonic()
    print(f"{time.strftime('%H:%M:%S')} --stop: started (pid {os.getpid()}, folder {install_dir()})", flush=True)
    try:
        print(f"{time.strftime('%H:%M:%S')} --stop: {stop_and_wait(folder=install_dir())} "
              f"({time.monotonic() - t:.1f} s)", flush=True)
        return 0
    except BaseException as exc:  # noqa: BLE001 - see the docstring
        print(f"{time.strftime('%H:%M:%S')} --stop: failed: {type(exc).__name__}: {exc}", flush=True)
        return 1


def _quiet_streams(log: Path) -> None:
    """The packaged Windows app has no console; send output to a log file instead of nowhere."""
    if sys.stdout is None or sys.stderr is None:
        log.parent.mkdir(parents=True, exist_ok=True)
        f = open(log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - lives as long as the process
        sys.stdout = sys.stdout or f
        sys.stderr = sys.stderr or f


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    path = settings_file()
    if args[:1] == ["mcp"]:
        # `atlas mcp list|add|remove|enable|disable|import|doctor`: a terminal command, so output stays on screen.
        from .config import Settings
        from .mcp_cli import run as mcp_cli

        load_settings(path, bundle_dir() / ".env.example")
        data_dir = Settings.from_env(dict(os.environ)).data_dir
        sys.exit(mcp_cli(args[1:], Path(data_dir) / "mcp_servers.json"))
    _quiet_streams(path.parent / "atlas.log")
    if "--stop" in args:
        # Used by the Start menu, the uninstaller and the installer (before it replaces files during an upgrade).
        run_stop()
        return

    root = bundle_dir()
    load_settings(path, root / ".env.example")
    if "--test-everything" in args:
        # A real run of every feature with the person's own keys and internet; the report lands next to atlas.log.
        from .featuretest import main as test_everything

        sys.exit(test_everything(path.parent))
    if "--benchmark" in args:
        # The Benchmark Lab: the execution loop's repeatable scenarios (simulated brain, no keys, no network), compared
        # with the last run on this PC. Results land in ~/.atlas/benchmarks/.
        from .benchlab import main as benchmark

        sys.exit(benchmark([], out_dir=path.parent / "benchmarks"))
    ui = root / "ui" if (root / "ui").is_dir() else root / "desktop" / "dist"
    os.environ.setdefault("ASSISTANT_UI_DIR", str(ui))
    os.environ["ATLAS_SETTINGS_FILE"] = str(path)
    url = f"http://127.0.0.1:{PORT}"
    # --background: started at sign-in. Run quietly; the desktop icon opens the window when wanted.
    show = not os.environ.get("ATLAS_NO_BROWSER") and "--background" not in args

    print(f"Atlas settings: {path}")
    if _already_running(PORT):
        print(f"Atlas is already running at {url}; opening it.")
        if show:
            open_window(url)
        return

    import uvicorn

    from .api import create_app

    def opener():
        for _ in range(120):
            if _already_running(PORT):
                open_window(url)
                return
            time.sleep(0.25)

    if show:
        threading.Thread(target=opener, daemon=True).start()
    print(f"Atlas is starting at {url}.")
    app = create_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning", log_config=None,
                                           # The window keeps a live-updates stream open; without a limit, quitting
                                           # waited for it forever and an upgrade found Atlas still running.
                                           timeout_graceful_shutdown=5))
    app.state.server = server
    from . import tray

    icon = tray.start(PORT, root / "icon.ico", lambda: open_window(url), os.environ.get("ASSISTANT_NAME") or "Atlas")
    try:
        server.run()
    finally:
        if icon is not None:
            icon.stop()


if __name__ == "__main__":
    main()
