"""The Atlas icon in the Windows notification area: Open, Pause listening, Check for updates, Turn off.

Closing the Atlas window leaves Atlas running here, so reminders and the start-at-sign-in setting keep
working. The menu talks to the local core over 127.0.0.1 like the app does."""

from __future__ import annotations

import json
import sys
import threading
import urllib.request
from collections.abc import Callable
from pathlib import Path


def _call(port: int, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method="GET" if body is None else "POST",
                                 headers={"content-type": "application/json", "x-atlas-client": "1"})
    with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310 - fixed localhost URL
        return json.loads(r.read() or b"{}")


def supported() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import PIL  # noqa: F401
        import pystray  # noqa: F401
    except ImportError:
        return False
    return True


def start(port: int, icon_path: Path | None, open_window: Callable[[], object], name: str = "Atlas"):
    """Show the tray icon on a background thread. Returns the icon (call .stop() on exit), or None."""
    if not supported():
        return None
    import pystray
    from PIL import Image, ImageDraw

    if icon_path and icon_path.exists():
        image = Image.open(icon_path)
    else:
        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(image)
        d.ellipse((4, 4, 60, 60), outline=(0, 229, 255, 255), width=6)
        d.ellipse((22, 22, 42, 42), fill=(0, 229, 255, 255))

    def paused(_item=None) -> bool:
        try:
            return bool(_call(port, "/api/listening").get("paused"))
        except OSError:
            return False

    def toggle(icon, _item) -> None:
        try:
            _call(port, "/api/listening", {"paused": not paused()})
        except OSError:
            pass
        icon.update_menu()

    def updates(icon, _item) -> None:
        try:
            info = _call(port, "/api/update")
        except OSError:
            return
        if info.get("available"):
            icon.notify(f"Version {info.get('latest')} is ready. Open Atlas > Settings to install it.", name)
        else:
            icon.notify(info.get("reason") or f"{name} is up to date ({info.get('current')}).", name)

    def quit_(icon, _item) -> None:
        try:
            _call(port, "/api/quit", {})
        except OSError:
            pass
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(f"Open {name}", lambda icon, item: open_window(), default=True),
        pystray.MenuItem("Pause listening", toggle, checked=paused),
        pystray.MenuItem("Check for updates", updates),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(f"Turn off {name}", quit_),
    )
    icon = pystray.Icon("atlas", image, name, menu)
    threading.Thread(target=icon.run, name="tray", daemon=True).start()
    return icon
