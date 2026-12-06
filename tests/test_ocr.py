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



def test_rows_rebuilt_from_word_positions():
    # what Windows gave on the CI runner: the names and the amounts as separate columns
    words = [(40, 30, 40, "HI-LO"), (180, 30, 40, "FOOD"), (300, 30, 40, "STORES"),
             (40, 105, 40, "Bread"), (40, 180, 40, "Milk"), (40, 255, 40, "SUBTOTAL"), (40, 330, 40, "TOTAL"),
             (520, 106, 38, "12.50"), (520, 181, 39, "18.75"), (520, 254, 40, "31.25"), (520, 331, 40, "31.25")]
    rows = ocr.rows_from_words(words)
    assert rows == ["HI-LO FOOD STORES", "Bread 12.50", "Milk 18.75", "SUBTOTAL 31.25", "TOTAL 31.25"]
    assert ocr.receipt_total(rows) == 31.25


def test_captions_never_overlap():
    from atlas import stt

    out = "ATLAS_CUE:0|2.0|The market opens at six\nATLAS_CUE:1.9|2.1|the rain stops by noon\nATLAS_TEXT:x"
    cues = stt.cues_from(out)
    assert cues[0][1] <= cues[1][0] and cues[1] == (1.9, 4.0, "the rain stops by noon")
