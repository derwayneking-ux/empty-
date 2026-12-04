"""Microsoft Phone Link, seen through Windows UI Automation. The only phone route Atlas uses for real calls.

Phone Link has no public API (Microsoft confirmed this on its Q&A site), so Atlas reads Phone Link's own windows
the way a screen reader does and presses Phone Link's own buttons. That gives Atlas:

- dialling: a tel: link opens the number in Phone Link; if Phone Link only fills in the number, Atlas presses its
  Call button, because the person already approved the call on Atlas's card;
- call state: an incoming call shows Accept/Decline; a call in progress shows an End call button; a connected call
  shows a running timer (00:05). Atlas reports only what those windows show, and says "not confirmed" otherwise;
- ending a call, answering and declining, by pressing those buttons.

What it cannot give, and what Atlas therefore never claims: the call's audio. Phone Link carries the audio over
Bluetooth between the phone and the PC's own speaker and microphone; no app can listen in or speak on it through
Phone Link, so Atlas can't hear or talk on these calls.

Everything Windows-specific is in WindowsPhoneLink. classify() is plain Python over the list of controls, so
the same code reads the real Phone Link, the fake Phone Link window the Windows tests open, and the simulator.
"""

from __future__ import annotations

import platform
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

ACCEPT = re.compile(r"^(accept|answer)\b", re.I)
DECLINE = re.compile(r"^(decline|reject|ignore)\b", re.I)
END = re.compile(r"^(end( call)?|hang ?up|end the call)\b", re.I)
CALL = re.compile(r"^(call|dial|start call)$", re.I)
TIMER = re.compile(r"^(?:\d{1,2}:)?\d{1,2}:\d{2}$")
CALLING = re.compile(r"^(calling|dialing|dialling|connecting|ringing)\b", re.I)
NOISE = re.compile(r"^(incoming (voice )?call|phone link|call|calls|calling.*|dialing.*|accept|answer|decline|reject|message|"
                   r"text|more options|close|minimi[sz]e|maximi[sz]e|mute|unmute|keypad|end call|end|hang up|"
                   r"transfer.*|use phone|switch to phone|speaker|hold|\d{1,2}:\d{2}(:\d{2})?)$", re.I)
PHONE_LINK_PROCESSES = ("phoneexperiencehost", "yourphone", "phonelink")
NUMBERISH = re.compile(r"^\+?[\d\s().-]{7,20}$")


@dataclass
class Control:
    kind: str  # "button" | "text" | "edit"
    name: str
    press: Any = None  # a callable for buttons on a real window


@dataclass
class Snapshot:
    """What Phone Link shows about calls right now."""
    kind: str  # "none" | "incoming" | "dialer" | "outgoing" | "active"
    caller: str = ""
    number: str = ""
    timer: str = ""
    buttons: dict[str, Any] = field(default_factory=dict)  # role -> press callable: accept, decline, call, end

    def public(self) -> dict[str, Any]:
        return {"kind": self.kind, "caller": self.caller, "number": self.number, "timer": self.timer, "buttons": sorted(self.buttons)}


def caller_from(texts: list[str]) -> str:
    for t in texts:
        t = (t or "").strip()
        if t and not NOISE.match(t) and len(t) <= 60:
            return t
    return ""


def classify(windows: list[list[Control]]) -> Snapshot:
    """Read Phone Link's windows (each a flat list of controls) into one snapshot. Calls beat the dialer."""
    best = Snapshot("none")
    rank = {"none": 0, "dialer": 1, "outgoing": 2, "active": 3, "incoming": 4}
    for controls in windows:
        buttons = {c.name.strip(): c for c in controls if c.kind == "button" and c.name}
        texts = [c.name.strip() for c in controls if c.kind == "text" and c.name and c.name.strip()]
        edits = [c.name.strip() for c in controls if c.kind == "edit" and c.name]
        roles: dict[str, Any] = {}
        for name, c in buttons.items():
            for role, rx in (("accept", ACCEPT), ("decline", DECLINE), ("end", END), ("call", CALL)):
                if rx.match(name) and role not in roles:
                    roles[role] = c.press
        timer = next((t for t in texts if TIMER.match(t)), "")
        number = next((t for t in [*texts, *edits] if NUMBERISH.match(t)), "")
        caller = caller_from(texts)
        if "accept" in roles:
            snap = Snapshot("incoming", caller or number or "Unknown caller", number, "", roles)
        elif "end" in roles:
            snap = Snapshot("active" if timer else "outgoing", caller or number, number, timer, roles)
        elif "call" in roles and number:
            snap = Snapshot("dialer", caller, number, "", roles)
        else:
            continue
        if rank[snap.kind] > rank[best.kind]:
            best = snap
    return best


class Driver(Protocol):
    simulated: bool

    def snapshot(self) -> Snapshot: ...
    def open_number(self, e164: str) -> None: ...
    def probe(self) -> dict[str, Any]: ...
    def dump(self) -> list[list[dict[str, str]]]: ...


class WindowsPhoneLink:
    """The real Phone Link on this PC (Windows only, needs the uiautomation package)."""

    simulated = False

    def __init__(self, title_hint: str | None = None):
        """title_hint is for tests only (a fake Phone Link window); for real, only Phone Link's own process counts,
        so a browser tab about Phone Link is never read or pressed."""
        import uiautomation as auto  # type: ignore[import-not-found]

        self.auto = auto
        self.title_hint = title_hint

    def _is_phone_link(self, w: Any) -> bool:
        try:
            import psutil

            name = psutil.Process(w.ProcessId).name().lower()
        except Exception:  # noqa: BLE001
            name = ""
        return any(p in name for p in PHONE_LINK_PROCESSES) or bool(self.title_hint and self.title_hint in (w.Name or "").lower())

    def _windows(self) -> list[list[Control]]:
        from ..computer.uia_thread import run

        return run(self._windows_here)

    def _windows_here(self) -> list[list[Control]]:
        # UI Automation is COM, and Atlas reads Phone Link from worker threads: initialise COM in each, as the rest of
        # Atlas's Windows code does. (The old reader skipped this; on GitHub's Windows runner it still read the window
        # but logged COM error 0x8001010d, so this is hardening, not a proven cause of missed calls.)
        with self.auto.UIAutomationInitializerInThread():
            return self._read()

    def _read(self) -> list[list[Control]]:
        out = []
        for w in self.auto.GetRootControl().GetChildren():
            if not self._is_phone_link(w):
                continue
            ctrls = []
            for ctrl, _depth in self.auto.WalkControl(w, maxDepth=10):
                t = ctrl.ControlTypeName
                name = (ctrl.Name or "").strip()
                if t == "ButtonControl":
                    ctrls.append(Control("button", name, lambda c=ctrl: self._press(c)))
                elif t == "TextControl" and name:
                    ctrls.append(Control("text", name))
                elif t == "EditControl":
                    try:
                        value = ctrl.GetValuePattern().Value
                    except Exception:  # noqa: BLE001
                        value = name
                    ctrls.append(Control("edit", (value or "").strip()))
            out.append(ctrls)
        return out

    def _press(self, ctrl: Any) -> None:
        """The semantic Invoke pattern first (works without moving the mouse), a click only as a fallback.
        Runs in the UI Automation thread, where the control was found (controls can't move between threads)."""
        from ..computer.uia_thread import in_uia_thread, run

        if not in_uia_thread():
            return run(self._press, ctrl)
        with self.auto.UIAutomationInitializerInThread():
            try:
                ctrl.GetInvokePattern().Invoke()
            except Exception:  # noqa: BLE001
                ctrl.Click(simulateMove=False)

    def snapshot(self) -> Snapshot:
        return classify(self._windows())

    def dump(self) -> list[list[dict[str, str]]]:
        return [[{"kind": c.kind, "name": c.name[:80]} for c in w] for w in self._windows()]

    def open_number(self, e164: str) -> None:
        import os

        os.startfile("tel:" + e164)  # type: ignore[attr-defined]  # noqa: S606 - a number the person approved

    def probe(self) -> dict[str, Any]:
        return {"platform": "Windows", "installed": phone_link_installed(), "running": phone_link_running(),
                "tel_handler": tel_handler(), "bluetooth": bluetooth_state()}


def phone_link_running() -> bool:
    try:
        import psutil

        return any(any(p in (proc.info.get("name") or "").lower() for p in PHONE_LINK_PROCESSES)
                   for proc in psutil.process_iter(["name"]))
    except Exception:  # noqa: BLE001
        return False


def phone_link_installed() -> bool | None:
    """Phone Link ships as the Microsoft.YourPhone app package."""
    import glob
    import os

    root = os.path.expandvars(r"%LOCALAPPDATA%\Packages")
    if not os.path.isdir(root):
        return None
    return bool(glob.glob(os.path.join(root, "Microsoft.YourPhone_*")))


def tel_handler() -> dict[str, Any]:
    """Which app Windows opens tel: links with (the person's choice in Settings, Default apps)."""
    try:
        import winreg  # type: ignore[import-not-found]

        key = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\tel\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            progid = winreg.QueryValueEx(k, "ProgId")[0]
    except OSError:
        return {"progid": "", "app": "", "phone_link": False,
                "note": "No app is chosen for phone links yet, so Windows will ask which app to use. Pick Phone Link and tick \"Always\"."}
    except ImportError:
        return {"progid": "", "app": "", "phone_link": False, "note": "Only on Windows."}
    app = progid
    try:
        import winreg  # type: ignore[import-not-found]

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid + r"\Application") as k:
            app = winreg.QueryValueEx(k, "ApplicationName")[0] or progid
    except OSError:
        pass
    is_pl = bool(re.search(r"phone ?link|yourphone", f"{progid} {app}", re.I))
    note = "" if is_pl else (f"Phone links open in {app!r}, not Phone Link. In Windows Settings, Apps, Default apps, search \"TEL\" and pick Phone Link.")
    return {"progid": progid, "app": app, "phone_link": is_pl, "note": note}


def bluetooth_state() -> str:
    """"on", "off" or "unknown". Phone Link calls need Bluetooth on the PC."""
    try:
        import asyncio

        from winrt.windows.devices.radios import Radio, RadioKind, RadioState  # type: ignore[import-not-found]

        async def read() -> str:
            radios = await Radio.get_radios_async()
            bt = [r for r in radios if r.kind == RadioKind.BLUETOOTH]
            if not bt:
                return "none"
            return "on" if any(r.state == RadioState.ON for r in bt) else "off"

        return asyncio.run(read())
    except Exception:  # noqa: BLE001 - package missing, or no permission
        return "unknown"


def default_driver() -> Driver | None:
    if platform.system() != "Windows":
        return None
    try:
        return WindowsPhoneLink()
    except Exception:  # noqa: BLE001 - uiautomation missing
        return None
