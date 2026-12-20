"""A real check of reading text in pictures with the Windows text recogniser (offline):
    python tests/windows_ocr_check.py"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from atlas import ocr  # noqa: E402

assert sys.platform == "win32", "run this on Windows"
img = Image.new("RGB", (900, 420), "white")
d = ImageDraw.Draw(img)
font = ImageFont.truetype("arial.ttf", 40)
for i, line in enumerate(["HI-LO FOOD STORES", "Bread          12.50", "Milk           18.75", "SUBTOTAL       31.25",
                          "TOTAL          31.25"]):
    d.text((40, 30 + i * 75), line, fill="black", font=font)
path = Path(tempfile.mkdtemp()) / "receipt.png"
img.save(path)
lines = ocr.read_image(path)
print("ok   read:", lines)
text = " ".join(lines).upper()
if "FOOD STORES" not in text or "BREAD" not in text or "MILK" not in text:
    print("FAIL the words were not read")
    sys.exit(1)
total = ocr.receipt_total(lines)
print(f"ok   the receipt's total: {total}")
if total != 31.25:
    print("FAIL the total was not found")
    sys.exit(1)
# the combined tools: a receipt's fields in one step, and the screen's text in one step
import asyncio  # noqa: E402

from atlas import scan  # noqa: E402

fields = scan.receipt_fields(lines)
print(f"ok   receipt fields: {fields}")
if fields["total"] != 31.25 or "HI-LO" not in fields["shop"].upper():
    print("FAIL the receipt fields were not read")
    sys.exit(1)
screen = asyncio.run(scan.build_scan_tools(None, None)["screen_text"].run({})).output
print(f"ok   screen_text read the screen ({len(screen)} characters)")
print("Windows OCR: check passed")
