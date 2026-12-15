"""Starting Atlas: `Atlas.exe` (or `atlas`) opens its window; `atlas mcp ...` manages MCP servers; `--stop` stops it.

Made to start reliably on an ordinary laptop:
- one copy only: a second start just opens the window of the one already running;
- if port 8765 is taken by another program, Atlas picks a free port instead of failing;
- the window is Edge or Chrome in app mode (its own window, no tabs), else the default browser;
- closing the app window turns Atlas off (unless it was started with --background);
- with no console (the installed app), output goes to atlas.log, and a start-up failure is shown in a message box
  instead of vanishing silently.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from typing import Any
from pathlib import Path

from .config import data_dir

DEFAULT_PORT = 8765


def _port_file() -> Path:
    return data_dir() / "port.txt"


def atlas_on(port: int, timeout: float = 1.5) -> bool:
    """Is Atlas (not some other program) answering on this port?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=timeout) as r:
            return r.status == 200 and json.loads(r.read().decode()).get("app") == "atlas"
    except (OSError, ValueError):
        return False


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if sys.platform != "win32":
            # The server binds with SO_REUSEADDR, so connections from the last run still in TIME_WAIT do not make the
            # port busy. (Not on Windows, where that option would let a second program share the port.)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def choose_port() -> int:
    if port_free(DEFAULT_PORT):
        return DEFAULT_PORT
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class InstanceLock:
    """One Atlas per user: an operating-system lock on a file in Atlas's folder. Two starts at the same moment cannot
    both get it (unlike only checking the port), and Windows or the system frees it when Atlas ends, even if it
    crashed."""

    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "atlas.lock")
        self.f = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        f = open(self.path, "a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self.f = f
        return True

    def release(self) -> None:
        if self.f is not None:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    self.f.seek(0)
                    msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(self.f.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            self.f.close()
            self.f = None


def running_port() -> int | None:
    """The port of an Atlas that is already running, if any."""
    candidates = [DEFAULT_PORT]
    try:
        candidates.insert(0, int(_port_file().read_text(encoding="utf-8").strip()))
    except (OSError, ValueError):
        pass
    return next((p for p in dict.fromkeys(candidates) if atlas_on(p)), None)


def browser_candidates() -> list[str]:
    if sys.platform == "win32":
        bases = [os.environ.get(v, "") for v in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
        rel = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"]
        return [str(Path(b) / r) for r in rel for b in bases if b and (Path(b) / r).exists()]
    if sys.platform == "darwin":
        apps = ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
        return [a for a in apps if Path(a).exists()]
    names = ("microsoft-edge", "google-chrome", "chromium", "chromium-browser")
    return [p for p in (shutil.which(n) for n in names) if p]


def open_window(url: str) -> subprocess.Popen | None:
    """Show Atlas in its own app window. Returns the window's process when there is one to watch."""
    profile = data_dir() / "window"
    for exe in browser_candidates():
        try:
            return subprocess.Popen(
                [exe, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1100,800", "--no-first-run",
                 "--no-default-browser-check"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        except OSError:
            continue
    webbrowser.open(url)
    return None


def stop(port: int | None = None) -> bool:
    port = port or running_port()
    if not port:
        return False
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", data=b"{}", method="POST",
                                 headers={"content-type": "application/json", "x-atlas-client": "1"})
    try:
        with urllib.request.urlopen(req, timeout=5):
            pass
    except OSError:
        return False
    for _ in range(40):
        if not atlas_on(port, 0.5):
            return True
        time.sleep(0.25)
    return False


def _log_to_file() -> Path:
    log = data_dir() / "atlas.log"
    if sys.stdout is None or sys.stderr is None:  # the installed app has no console
        f = open(log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - lives as long as the process
        sys.stdout = f
        sys.stderr = f
    return log


def show_error(title: str, text: str) -> None:
    print(f"{title}: {text}", file=sys.stderr, flush=True)
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
        except Exception:  # noqa: BLE001
            pass


SAFE_AFTER = 2  # failed starts in a row before Atlas starts in safe mode


def _starts_file():
    return data_dir() / "starts.json"


def begin_start() -> bool:
    """Count this start as failed until it finishes; after SAFE_AFTER failed starts in a row, use safe mode.

    Returns True when this start is in safe mode."""
    try:
        failed = int(json.loads(_starts_file().read_text(encoding="utf-8")).get("failed", 0))
    except (OSError, ValueError, AttributeError, TypeError):
        failed = 0
    if failed >= SAFE_AFTER:
        os.environ["ATLAS_SAFE"] = "1"
        print(f"{failed} starts in a row did not finish: starting in safe mode (the core only).", flush=True)
    _starts_file().write_text(json.dumps({"failed": failed + 1}), encoding="utf-8")
    return os.environ.get("ATLAS_SAFE") == "1"


def start_finished() -> None:
    _starts_file().write_text(json.dumps({"failed": 0}), encoding="utf-8")


class Watchdog:
    """Notices when Atlas has stopped answering on this computer (every `every` seconds, `misses` times in a row) and
    restarts it, at most `limit` times an hour, so one stuck moment does not leave you without Atlas."""

    def __init__(self, ping, restart, every: float = 45.0, misses: int = 4, limit: int = 3, clock=time.monotonic):
        self.ping, self.restart, self.every, self.misses, self.limit, self.clock = ping, restart, every, misses, limit, clock
        self.missed, self.restarts = 0, []

    def check(self) -> bool:
        """One look; True when it restarted Atlas."""
        if self.ping():
            self.missed = 0
            return False
        self.missed += 1
        if self.missed < self.misses:
            return False
        now = self.clock()
        self.restarts = [t for t in self.restarts if now - t < 3600]
        if len(self.restarts) >= self.limit:
            return False  # restarting again would not help: leave it for the user (and safe mode)
        self.restarts.append(now)
        self.missed = 0
        self.restart()
        return True


def _restart_atlas(show: bool) -> None:
    """Start a fresh Atlas, then end this stuck one."""
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} Atlas stopped answering: the watchdog restarts it.", flush=True)
    me = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "atlas"]
    subprocess.Popen(me + ([] if show else ["--background"]), close_fds=True,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0))
    os._exit(3)


def serve(port: int, show: bool) -> None:
    import uvicorn

    from .server import create_app, first_run_note

    first_run_note()
    begin_start()
    app = create_app(port)
    if not os.environ.get("ATLAS_SAFE") and not os.environ.get("ATLAS_NO_GUARD"):
        from .guard import start

        try:  # the independent watchdog, in its own process; it ends when Atlas ends
            app.state.guard_token = start(port, data_dir())
        except OSError as exc:
            print(f"The watchdog could not start: {exc}", flush=True)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", log_config=None,
                                          timeout_graceful_shutdown=3))
    app.state.server = server
    url = f"http://127.0.0.1:{port}"

    def started_ok() -> None:  # it started: the count of failed starts goes back to 0
        for _ in range(240):
            if server.started:
                start_finished()
                return
            time.sleep(0.25)

    threading.Thread(target=started_ok, daemon=True).start()

    def window_watch() -> None:
        for _ in range(120):
            if server.started:
                break
            time.sleep(0.25)
        if not server.started:
            return
        proc = open_window(url)
        if proc is None:
            return
        opened = time.monotonic()
        proc.wait()
        # Closing the app window turns Atlas off. (If the browser handed the window to a copy that was already
        # running, this process ends at once; then Atlas keeps running and "Turn off" in the window stops it.)
        if time.monotonic() - opened > 5:
            server.should_exit = True

    if show:
        threading.Thread(target=window_watch, daemon=True).start()

    def watch() -> None:  # the watchdog: is Atlas still answering?
        dog = Watchdog(lambda: atlas_on(port), lambda: (_port_file().unlink(missing_ok=True), _restart_atlas(show)))
        while not server.started:
            time.sleep(1)
        while not server.should_exit:
            time.sleep(dog.every)
            if not server.should_exit:
                dog.check()

    if not os.environ.get("ATLAS_NO_WATCHDOG"):
        threading.Thread(target=watch, daemon=True).start()
    tray: dict[str, Any] = {}

    def tray_later() -> None:  # the icon in the notification area, once Atlas answers
        for _ in range(240):
            if server.started:
                break
            time.sleep(0.25)
        if not server.started or server.should_exit:
            return
        try:
            from .tray import start as start_tray

            tray["icon"] = start_tray(url, lambda: open_window(url))
        except Exception as exc:  # noqa: BLE001 - Atlas works without its tray icon
            print(f"No tray icon: {type(exc).__name__}: {exc}", flush=True)

    threading.Thread(target=tray_later, daemon=True).start()
    _port_file().write_text(str(port), encoding="utf-8")
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} Atlas is running at {url} (data: {data_dir()})", flush=True)
    try:
        server.run()
    finally:
        if tray.get("icon") is not None:  # its thread must not keep Atlas from ending
            try:
                tray["icon"].stop()
            except Exception:  # noqa: BLE001
                pass
        try:
            _port_file().unlink()
        except OSError:
            pass


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    cli_out = os.environ.pop("ATLAS_CLI_OUT", None)
    if cli_out:  # started by atlas-cli.exe: what is printed goes back to that console
        sys.stdout = sys.stderr = open(cli_out, "w", encoding="utf-8", buffering=1)  # noqa: SIM115
    if args[:1] == ["mcp"]:
        # A terminal command: output stays on screen.
        from .mcp_cli import run

        sys.exit(run(args[1:], data_dir() / "mcp_servers.json"))
    if "--version" in args:
        from . import __version__

        print(__version__)
        return
    log = _log_to_file()
    if sys.platform == "win32":  # real pixels on every monitor, whatever its scaling
        from .computer import set_dpi_aware

        set_dpi_aware()
    try:
        if "--repair" in args:
            from .repair import repair

            lines = repair(data_dir(), running=running_port() is not None)
            print("\n".join(lines), flush=True)
            if getattr(sys, "frozen", False) and not cli_out:  # the installed app has no console: show what was done
                show_error("Repair Atlas", "\n".join(lines))
            return
        if args[:1] == ["--guard"] and len(args) >= 3:  # the independent watchdog's own process
            from .guard import run

            run(int(args[1]), int(args[2]), data_dir() / "activity.log", os.environ.pop("ATLAS_GUARD_TOKEN", ""))
            return
        if args[:1] == ["--apply-update"] and len(args) >= 3:  # the update helper, also used by the Windows build test
            from .updater import launch

            app = Path(sys.executable) if getattr(sys, "frozen", False) else Path(args[4]) if len(args) > 4 else Path(sys.executable)
            old = Path(args[2]) if args[2] else None
            print(launch(Path(args[1]), old, app, data_dir(), args[3] if len(args) > 3 else "?"), flush=True)
            return
        if "--stop" in args:
            print("Atlas stopped." if stop() else "Atlas was not running.", flush=True)
            return
        show = "--background" not in args and not os.environ.get("ATLAS_NO_WINDOW")
        if "--safe" in args:
            os.environ["ATLAS_SAFE"] = "1"
        already = running_port()
        lock = InstanceLock()
        if not already and not lock.acquire():  # another Atlas is starting this very moment: wait for it
            for _ in range(40):
                time.sleep(0.5)
                already = running_port()
                if already:
                    break
            if not already:
                print("Another Atlas is starting; this one stops.", flush=True)
                return
        if already:
            if show:
                open_window(f"http://127.0.0.1:{already}")
            return
        try:
            serve(choose_port(), show)
        finally:
            lock.release()
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - see show_error: never fail silently
        print(traceback.format_exc(), flush=True)
        show_error("Atlas could not start", f"{type(exc).__name__}: {exc}\n\nDetails are in {log}")
        sys.exit(1)


if __name__ == "__main__":
    main()
