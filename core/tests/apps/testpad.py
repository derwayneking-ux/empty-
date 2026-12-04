"""Minimal GTK text editor for the desktop acceptance tests.

ctrl+s opens a real GTK "Save" file chooser (a separate dialog window), so tests exercise
dialog detection, typing into another window's field and verifying the file on disk.
Usage: python testpad.py <default-folder>
"""
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

folder = sys.argv[1] if len(sys.argv) > 1 else "."
win = Gtk.Window(title="TestPad - Untitled")
win.set_default_size(480, 320)
view = Gtk.TextView()
view.get_accessible().set_name("Document")
scroll = Gtk.ScrolledWindow()
scroll.add(view)
win.add(scroll)


def save():
    dlg = Gtk.FileChooserDialog(title="Save Document", parent=win, action=Gtk.FileChooserAction.SAVE)
    dlg.add_buttons("_Cancel", Gtk.ResponseType.CANCEL, "_Save", Gtk.ResponseType.ACCEPT)
    dlg.set_current_folder(folder)
    dlg.set_current_name("untitled.txt")
    dlg.set_do_overwrite_confirmation(True)
    if dlg.run() == Gtk.ResponseType.ACCEPT:
        path = dlg.get_filename()
        buf = view.get_buffer()
        with open(path, "w", encoding="utf-8") as f:
            f.write(buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True))
        win.set_title("TestPad - " + path.rsplit("/", 1)[-1])
    dlg.destroy()


def on_key(_w, ev):
    if ev.state & Gdk.ModifierType.CONTROL_MASK and ev.keyval in (Gdk.KEY_s, Gdk.KEY_S):
        save()
        return True
    return False


win.connect("key-press-event", on_key)
win.connect("destroy", Gtk.main_quit)
win.show_all()
Gtk.main()
