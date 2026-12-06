"""OCR: the parts that do not need Windows (the real recogniser runs in windows_ocr_check.py, in CI)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from atlas import ocr
from atlas.tools import ToolError


def test_a_receipts_total():
    assert ocr.receipt_total(["HI-LO", "Bread 12.50", "SUBTOTAL 31.25", "VAT 0.00", "TOTAL 31.25"]) == 31.25
    assert ocr.receipt_total(["Total due: TT$ 1,204.90"]) == 1204.90
    assert ocr.receipt_total(["Gesamt", "TOTAL 12,40"]) == 12.40  # a comma for the decimal point
    assert ocr.receipt_total(["No amounts here"]) is None


def test_only_pictures(tmp_path):
    if sys.platform != "win32":
        with pytest.raises(ToolError, match="Windows only"):
            ocr.read_image(Path("x.png"))
