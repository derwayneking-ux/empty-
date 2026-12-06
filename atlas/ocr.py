"""Reading text in pictures (OCR) with the text recogniser built into Windows: offline, nothing sent anywhere.

Screenshots, photos of documents, receipts or signs: the words come back as lines of text. For a receipt, Atlas
also picks out the total (the last amount on a line that says total), so it can be noted as spending if you want.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime] | Out-Null
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:ATLAS_OCR_IN)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($engine -eq $null) { Write-Output 'ATLAS_NO_OCR'; exit 0 }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
Write-Output 'ATLAS_OCR_START'
$inv = [Globalization.CultureInfo]::InvariantCulture
foreach ($line in $result.Lines) { foreach ($w in $line.Words) {
  $b = $w.BoundingRect
  Write-Output ('W|' + $b.X.ToString($inv) + '|' + $b.Y.ToString($inv) + '|' + $b.Height.ToString($inv) + '|' + $w.Text)
} }
"""


def rows_from_words(words: list[tuple[float, float, float, str]]) -> list[str]:
    """Windows reads columns as separate lines ("TOTAL" apart from "31.25"); put words back into the rows they are on,
    left to right, by where they sit on the page."""
    rows: list[list[tuple[float, float, float, str]]] = []
    for w in sorted(words, key=lambda w: w[1] + w[2] / 2):
        mid = w[1] + w[2] / 2
        row = next((r for r in rows if abs(mid - (r[0][1] + r[0][2] / 2)) < max(r[0][2], w[2]) * 0.6), None)
        if row is None:
            rows.append([w])
        else:
            row.append(w)
    return [" ".join(x[3] for x in sorted(r, key=lambda x: x[0])) for r in rows]


def read_image(path: Path, timeout: float = 120) -> list[str]:
    """The lines of text Windows reads in a picture."""
    if sys.platform != "win32":
        raise ToolError("Reading text in pictures uses the text recogniser built into Windows, so it works on Windows only.")
    if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff"):
        raise ToolError("Give a picture: PNG, JPEG, BMP, GIF or TIFF.")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS],
                       capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace",
                       env={**os.environ, "ATLAS_OCR_IN": str(path.resolve())},
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = r.stdout or ""
    if "ATLAS_NO_OCR" in out:
        raise ToolError("Windows has no text recogniser for your language. Add the language (with its optical "
                        "character recognition part) in Settings, Time & language.")
    if r.returncode != 0 or "ATLAS_OCR_START" not in out:
        raise ToolError("Windows could not read the picture: " + (r.stderr or out).strip()[-300:])
    words = []
    for ln in out.split("ATLAS_OCR_START", 1)[1].splitlines():
        parts = ln.strip().split("|", 4)
        if len(parts) == 5 and parts[0] == "W":
            try:
                words.append((float(parts[1]), float(parts[2]), float(parts[3]), parts[4]))
            except ValueError:
                continue
    return rows_from_words(words)


def receipt_total(lines: list[str]) -> float | None:
    """The total on a receipt: the amount on the last line that says total (not subtotal), if any."""
    total = None
    for ln in lines:
        low = ln.lower()
        if "total" in low and "sub" not in low:
            amounts = re.findall(r"(\d{1,6}(?:[,]\d{3})*[.,]\d{2})", ln)
            if amounts:
                total = float(amounts[-1].replace(",", "") if amounts[-1].count(",") and "." in amounts[-1]
                              else amounts[-1].replace(",", "."))
    return total


def build_ocr_tools() -> dict[str, Tool]:
    async def ocr(a):
        import asyncio

        from . import builtin

        src = str(a.get("source") or "").strip()
        p = builtin.inside(src)
        if not p.is_file():
            raise builtin.missing(src)
        lines = await asyncio.to_thread(read_image, p)
        if not lines:
            return ToolResult(True, "No text was found in that picture.")
        total = receipt_total(lines)
        extra = f"\n(It looks like a receipt with a total of {total:,.2f}.)" if total is not None else ""
        return ToolResult(True, wrap_untrusted(f"text read from {p.name}", "\n".join(lines)).render() + extra)

    return {
        "ocr_read": Tool("ocr_read", "Read the text in a picture (a screenshot, photo of a document, receipt or sign) in "
                         "Atlas's folder, offline with the Windows text recogniser.",
                         _obj({"source": {"type": "string"}}, ["source"]), lambda a: Risk.READ, ocr),
    }
