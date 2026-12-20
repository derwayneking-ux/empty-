"""Reading receipts, forms and handwriting, and combined tools for the chains people use most.

- form_read: the AI that can see pulls the fields out of a picture (a receipt, a form, a handwritten note, a business
  card) as plain structured data. Nothing is saved unless you ask, and then it asks first, showing what was read.
- receipt_scan: a receipt read offline with Windows' own text reader: the shop, the date and the total, ready to note
  as spending (asks first).
- screen_text: a screenshot and the text read from it in one step, offline (Windows).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Awaitable, Callable

from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

KINDS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")
READ_FORM = ("Read this picture of a {kind} and pull out its fields. Reply with JSON only: an object whose keys are "
             "short field names and whose values are exactly what is written (text or numbers), for example "
             "{{\"shop\": \"...\", \"date\": \"...\", \"total\": 31.25}}. {wanted}Use null for a field you cannot read. "
             "Do not guess.")
DATE = re.compile(r"\b(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2})\b")


def fields_from(text: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        d = None
    if not isinstance(d, dict):
        raise ToolError("The AI could not read fields from that picture; try a sharper photo.")
    return {str(k)[:40]: v for k, v in list(d.items())[:30] if isinstance(v, (str, int, float, bool)) or v is None}


def receipt_fields(lines: list[str]) -> dict[str, Any]:
    from .ocr import receipt_total

    shop = next((ln.strip() for ln in lines if re.search(r"[A-Za-z]{3}", ln)), "")
    date = next((m.group(1) for ln in lines for m in [DATE.search(ln)] if m), None)
    return {"shop": shop[:60], "date": date, "total": receipt_total(lines)}


def _amount(v) -> float | None:
    try:
        return round(float(str(v).replace(",", "").replace("$", "").strip()), 2)
    except (TypeError, ValueError):
        return None


def build_scan_tools(look: Callable[[bytes, str], Awaitable[str]],
                     save_spending: Callable[[dict[str, Any]], Awaitable[Any]]) -> dict[str, Tool]:
    def picture(rel: str) -> Path:
        from . import builtin

        p = builtin.inside(str(rel or "").strip())
        if not p.is_file():
            raise builtin.missing(str(rel))
        if p.suffix.lower() not in KINDS:
            raise ToolError("Give a picture: PNG, JPEG, BMP, GIF, TIFF or WebP.")
        return p

    async def save(d: dict[str, Any], save_to: str) -> str:
        if save_to != "spending":
            return ""
        amount = _amount(d.get("total") or d.get("amount"))
        if amount is None:
            return " No total could be read, so nothing was noted as spending."
        what = str(d.get("shop") or d.get("store") or d.get("merchant") or "receipt")[:60]
        await save_spending({"amount": amount, "what": what})
        return f" Noted {amount:,.2f} at {what} as spending."

    async def form(a):
        import asyncio

        from .computer import png_for_ai

        p = picture(a.get("source"))
        kind = str(a.get("kind") or "receipt, form or note")[:40]
        wanted = [str(f)[:40] for f in (a.get("fields") or []) if str(f).strip()][:20]
        hint = ("Read at least these fields: " + ", ".join(wanted) + ". ") if wanted else ""
        png = await asyncio.to_thread(png_for_ai, p)
        d = fields_from(await look(png, READ_FORM.format(kind=kind, wanted=hint)))
        note = await save(d, str(a.get("save_to") or ""))
        shown = "\n".join(f"- {k}: {v}" for k, v in d.items())
        return ToolResult(True, wrap_untrusted(f"what was read from {p.name}", shown).render() + note
                          + ("" if note else " Check it, and say if any of it should be saved."), d)

    async def receipt(a):
        import asyncio

        from .ocr import read_image

        p = picture(a.get("source"))
        lines = await asyncio.to_thread(read_image, p)
        if not lines:
            raise ToolError("No text was found on that receipt; try form_read, which uses the AI that can see.")
        d = receipt_fields(lines)
        note = await save(d, str(a.get("save_to") or ""))
        return ToolResult(True, f"Receipt from {d['shop'] or '?'}" + (f", {d['date']}" if d["date"] else "")
                          + (f": total {d['total']:,.2f}." if d["total"] is not None else ": no total found.") + note, d)

    async def screen(a):
        import asyncio

        from . import computer
        from .ocr import read_image

        info = await asyncio.to_thread(computer.screenshot)
        lines = await asyncio.to_thread(read_image, computer.shot_path(str(info["id"])))
        return ToolResult(True, wrap_untrusted("text on the screen", "\n".join(lines) or "(no text found)").render())

    s = {"type": "string"}
    save_param = {"type": "string", "enum": ["", "spending"], "description": "spending: note the total as spending (asks first)"}
    return {
        "form_read": Tool("form_read", "Read the fields of a picture in Atlas's folder (receipt, form, handwritten note, "
                          "business card) with the AI that can see; save_to spending notes a receipt's total (asks).",
                          _obj({"source": s, "kind": s, "fields": {"type": "array", "items": s}, "save_to": save_param},
                               ["source"]),
                          lambda a: Risk.WRITE if a.get("save_to") else Risk.EXTERNAL, form),
        "receipt_scan": Tool("receipt_scan", "Read a receipt picture offline (Windows): the shop, date and total; save_to "
                             "spending notes it (asks).", _obj({"source": s, "save_to": save_param}, ["source"]),
                             lambda a: Risk.WRITE if a.get("save_to") else Risk.READ, receipt),
        "screen_text": Tool("screen_text", "Take a screenshot and read the text on it, offline (Windows), in one step.",
                            _obj({}, []), lambda a: Risk.READ, screen),
    }
