"""Living on the device: start Atlas quietly when the user signs in (Windows), without a window.

Uses the per-user Run key, so it needs no admin rights and only affects the signed-in Windows account."""

from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "Atlas"


def _exe() -> Path | None:
    """The installed Atlas.exe, or None when running from source (nothing sensible to start at sign-in)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable)
    return None


def autostart_status() -> dict[str, object]:
    if sys.platform != "win32":
        return {"supported": False, "enabled": False, "reason": "Start-at-sign-in is set up by the Windows installer only."}
    exe = _exe()
    if exe is None:
        return {"supported": False, "enabled": False, "reason": "Only the installed app can start at sign-in."}
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            value, _ = winreg.QueryValueEx(k, VALUE)
        return {"supported": True, "enabled": str(exe).lower() in str(value).lower()}
    except OSError:
        return {"supported": True, "enabled": False}


def set_autostart(enabled: bool) -> dict[str, object]:
    st = autostart_status()
    if not st["supported"]:
        raise RuntimeError(str(st.get("reason")))
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, f'"{_exe()}" --background')
        else:
            try:
                winreg.DeleteValue(k, VALUE)
            except FileNotFoundError:
                pass
    return autostart_status()
