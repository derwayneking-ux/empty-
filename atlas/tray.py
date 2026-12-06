"""Atlas in the Windows notification area (the tray): its icon, its state in the tooltip, and a menu to open the
window, stop everything, or turn Atlas off. Windows only; the menu talks to Atlas on this computer like the window."""

from __future__ import annotations

import json
import os
import sys
import threading
import urllib.request
from pathlib import Path
from typing import Any, Callable


def _post(url: str, path: str) -> None:
    req = urllib.request.Request(url + path, data=b"{}", method="POST",
                                 headers={"content-type": "application/json", "x-atlas-client": "1"})
    urllib.request.urlopen(req, timeout=10).read()


def _status(url: str) -> str:
    try:
        h = json.loads(urllib.request.urlopen(url + "/api/health", timeout=5).read())
    except Exception:  # noqa: BLE001
        return "Atlas: not answering"
    if h.get("stopped"):
        return "Atlas: stopped (unlock in the window)"
    return "Atlas: safe mode" if h.get("safe_mode") else "Atlas: ready"


def start(url: str, open_window: Callable[[], Any], icon_file: Path | None = None) -> Any | None:
    """Show the tray icon (in its own thread); returns it, to stop it when Atlas stops, or None where there is none."""
    if sys.platform != "win32" or os.environ.get("ATLAS_NO_TRAY"):
        return None
    import pystray
    from PIL import Image

    icon_file = icon_file or Path(__file__).with_name("ui") / "icon.png"
    image = Image.open(icon_file).convert("RGBA").resize((64, 64))

    def stop_all(icon, item):
        try:
            _post(url, "/api/stop-everything")
        finally:
            icon.title = _status(url)

    def quit_atlas(icon, item):
        try:
            _post(url, "/api/quit")
        finally:
            icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open Atlas", lambda icon, item: open_window(), default=True),
        pystray.MenuItem(lambda item: _status(url), None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Stop everything", stop_all),
        pystray.MenuItem("Turn off Atlas", quit_atlas),
    )
    icon = pystray.Icon("Atlas", image, "Atlas: ready", menu)
    icon.run_detached()

    def keep_title() -> None:  # the tooltip follows Atlas's state
        import time

        while getattr(icon, "_running", True) and icon.visible:
            try:
                icon.title = _status(url)
            except Exception:  # noqa: BLE001
                pass
            time.sleep(15)

    threading.Thread(target=keep_title, daemon=True).start()
    return icon
