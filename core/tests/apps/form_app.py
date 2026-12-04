"""Small GTK app used by the desktop integration tests (run under a Python with GTK bindings)."""
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

title = sys.argv[1] if len(sys.argv) > 1 else "Atlas Test Form"
win = Gtk.Window(title=title)
win.set_default_size(360, 220)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
entry = Gtk.Entry()
entry.get_accessible().set_name("Name")
save = Gtk.Button(label="Save")
status = Gtk.Label(label="idle")
counter = {"n": 0}


def on_save(_btn):
    counter["n"] += 1
    status.set_text(f"saved: {entry.get_text()}")


def on_key(_w, ev):
    if ev.keyval == 65474:  # F5
        status.set_text("refreshed")
    return False


save.connect("clicked", on_save)
win.connect("key-press-event", on_key)
for w in (entry, save, status):
    box.pack_start(w, False, False, 0)
win.add(box)
win.connect("destroy", Gtk.main_quit)
win.show_all()
Gtk.main()
