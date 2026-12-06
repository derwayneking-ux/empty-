"""A real check of clipboard history on Windows: what is copied is kept, a private copy is not.
    python tests/windows_clipboard_check.py"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from atlas.clipboard import ClipboardHistory, Win32Clipboard  # noqa: E402

assert sys.platform == "win32", "run this on Windows"
board = Win32Clipboard()
h = ClipboardHistory(lambda: True, lambda: board)
h.poll()
board.write(f"Atlas clipboard check {int(time.time())}")
time.sleep(0.3)
text, private = board.read()
assert text.startswith("Atlas clipboard check") and not private, (text, private)
assert h.poll() and h.items[-1]["text"] == text, h.items
print(f"ok   a copy is kept: {text!r}")
board.write("Card for the shop", private=True)
time.sleep(0.3)
assert board.read()[1] is True, "the private flag was not set"
h.poll()
assert h.items[-1]["text"] == text, "a private copy was kept"
print("ok   a copy marked private by a password manager is not kept")
board.write("Tr0ub4dor&3xyz")
h.poll()
assert h.items[-1]["text"] == text, "a password was kept"
print("ok   a password is not kept")
print("Windows clipboard: all checks passed")
