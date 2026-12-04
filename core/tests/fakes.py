"""In-memory desktop for unit tests of the controller, risk rules and engine wiring.

It models a few windows and an accessibility tree with real state changes, so the
controller's observe-and-verify logic is exercised. Real-desktop behaviour is covered by
test_desktop_linux.py, which drives actual GTK apps on an X display.
"""

from __future__ import annotations

from atlas_core.computer.base import Capabilities, ComputerError, Element, Monitor, Screenshot, Window

PNG_1x1 = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000")


class FakeBackend:
    name = "fake"

    def __init__(self):
        self.windows_ = [
            Window("100", "Notes", 11, "gedit", 0, 0, 400, 300, focused=True),
            Window("200", "Terminal", 22, "xterm", 400, 0, 400, 300),
            Window("300", "Settings", 33, "gnome-control-center", 0, 300, 400, 300),
        ]
        self.els = {
            11: [Element("11:0", "frame", "Notes", 0, ["enabled"]),
                 Element("11:0/0", "text", "Body", 1, ["enabled", "editable"], text="", bounds=[10, 10, 300, 200]),
                 Element("11:0/1", "push button", "Save", 1, ["enabled"], ["click"], bounds=[10, 250, 60, 30]),
                 Element("11:0/2", "push button", "Delete note", 1, ["enabled"], ["click"], bounds=[80, 250, 60, 30]),
                 Element("11:0/3", "password text", "Password", 1, ["enabled", "editable"], text=""),
                 Element("11:0/4", "label", "status", 1, ["enabled"], text="idle")],
            22: [Element("22:0", "frame", "Terminal", 0, ["enabled"]), Element("22:0/0", "terminal", "", 1, ["enabled"], text="$ ")],
            33: [Element("33:0", "frame", "Settings", 0, ["enabled"]), Element("33:0/0", "toggle button", "Wi-Fi", 1, ["enabled"], ["toggle"])],
        }
        self.focus_locked = False  # simulate a window manager that refuses focus changes
        self.typed: list[tuple[str, str]] = []
        self.clip = ""
        self.launched: list[list[str]] = []
        self.events: list[str] = []

    def process_name(self, pid):
        return {11: "gedit", 22: "xterm", 33: "gnome-control-center"}.get(pid, "")

    def capabilities(self):
        return Capabilities("fake", self.name, True, True, True, True, True, True, [])

    def monitors(self):
        return [Monitor(0, 0, 0, 800, 600, True), Monitor(1, 800, 0, 1920, 1080, scale=2.0)]

    def windows(self):
        return list(self.windows_)

    def focused_window(self):
        return next((w for w in self.windows_ if w.focused), None)

    def focus_window(self, wid):
        if self.focus_locked:
            return
        for w in self.windows_:
            w.focused = w.id == wid

    def launch(self, argv):
        self.launched.append(argv)
        pid = 44
        self.windows_.append(Window("400", "Untitled - Calculator", pid, "gnome-calculator", 50, 50, 300, 300))
        self.els[pid] = [Element("44:0", "frame", "Calculator", 0, ["enabled"])]
        return pid

    def screenshot(self, region=None):
        region = region or (0, 0, 800, 600)
        return Screenshot(PNG_1x1 + bytes(str(self.els[11][5].text), "utf8"), region, region[2] * 2, region[3] * 2)

    def cursor(self):
        return (5, 5)

    def _find(self, ref):
        pid = int(ref.split(":")[0])
        for e in self.els.get(pid, []):
            if e.ref == ref:
                return e
        raise ComputerError(f"Element {ref} no longer exists")

    def ax_tree(self, pid=None, max_nodes=300):
        out = [e for p, els in self.els.items() if pid in (None, p) for e in els]
        return [Element(**e.__dict__) for e in out][:max_nodes], False

    def ax_read(self, ref):
        return Element(**self._find(ref).__dict__)

    def ax_action(self, ref, action=None, expect_role=None, expect_name=None):
        e = self._find(ref)
        if e.name == "Save":
            self.els[11][5].text = "saved: " + (self.els[11][1].text or "")
        self.events.append(f"action {ref}")
        return "click"

    def ax_set_text(self, ref, text, expect_role=None, expect_name=None):
        e = self._find(ref)
        if "editable" not in e.states:
            raise ComputerError("This label is not an editable text field.")
        e.text = text

    def ax_focus(self, ref):
        self.events.append(f"focus {ref}")

    def move(self, x, y):
        self.events.append(f"move {x},{y}")

    def click(self, x, y, button="left", count=1):
        self.events.append(f"click {x},{y} {button} x{count}")
        if self.els[11][2].bounds and 10 <= x < 70 and 250 <= y < 280:
            self.ax_action("11:0/1")

    def drag(self, *a):
        self.events.append(f"drag {a}")

    def scroll(self, *a):
        self.events.append(f"scroll {a}")

    def type_text(self, text):
        w = self.focused_window()
        self.typed.append((w.id, text))
        if w.id == "100":
            self.els[11][1].text = (self.els[11][1].text or "") + text

    def key(self, combo):
        self.events.append(f"key {combo}")

    def clipboard_get(self):
        return self.clip

    def clipboard_set(self, text):
        self.clip = text


def _fake_window_ops():
    """Window management and opening files for FakeBackend, with real state changes."""

    def window_state(self, wid, state):
        w = next((x for x in self.windows_ if x.id == wid), None)
        if w is None:
            raise ComputerError("gone")
        if state == "close":
            if w.app == "gedit" and getattr(self, "unsaved", False):
                self.windows_.append(Window("150", "Save changes?", w.pid, "gedit", 50, 50, 200, 100))
                return
            self.windows_.remove(w)
        elif state == "maximize":
            w.x, w.y, w.width, w.height = 0, 0, 800, 600
        elif state == "minimize":
            w.focused = False
        elif state == "restore":
            w.width, w.height = 400, 300

    def window_move(self, wid, x, y, width, height):
        w = next(x_ for x_ in self.windows_ if x_.id == wid)
        w.x, w.y, w.width, w.height = x, y, width, height

    def open_path(self, target):
        self.events.append(f"open {target}")
        self.windows_.append(Window("500", target.rsplit("/", 1)[-1], 55, "viewer", 10, 10, 300, 200))

    FakeBackend.window_state = window_state
    FakeBackend.window_move = window_move
    FakeBackend.open_path = open_path


_fake_window_ops()
