"""Covers and thumbnails made on the computer, with no paid image service: a book or ebook cover, a YouTube thumbnail,
a square post, a podcast cover. A colour gradient in a palette, a large title fitted to the space, a subtitle and an
author or channel name. Simple and clean, to use as is or as a starting point."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from . import builtin
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

SIZES = {"book": (1600, 2560), "thumbnail": (1280, 720), "square": (1080, 1080), "podcast": (3000, 3000),
         "story": (1080, 1920)}
PALETTES = {  # top colour, bottom colour, text colour
    "carnival": ((214, 31, 128), (255, 146, 43), (255, 255, 255)),
    "ocean": ((0, 150, 170), (8, 36, 84), (255, 255, 255)),
    "forest": ((46, 125, 50), (10, 50, 30), (245, 245, 220)),
    "night": ((25, 25, 60), (5, 5, 15), (120, 255, 170)),
    "sunset": ((255, 94, 77), (90, 24, 154), (255, 248, 230)),
    "sand": ((250, 236, 205), (214, 170, 110), (60, 40, 20)),
    "mono": ((40, 40, 40), (0, 0, 0), (255, 255, 255)),
}


def _font(size: int):
    from PIL import ImageFont

    for name in ("arialbd.ttf", "seguisb.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)  # Pillow's own scalable font


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + ([line] if line else [])


def _fit(draw, text: str, width: int, height: int, start: int) -> tuple[Any, list[str]]:
    """The biggest font size at which the text fits in the box."""
    size = start
    while size > 12:
        font = _font(size)
        lines = _wrap(draw, text, font, width)
        if len(lines) * size * 1.15 <= height and all(draw.textlength(x, font=font) <= width for x in lines):
            return font, lines
        size = int(size * 0.9)
    font = _font(12)
    return font, _wrap(draw, text, font, width)


def make_cover(title: str, kind: str = "book", subtitle: str = "", author: str = "", palette: str = "carnival"):
    from PIL import Image, ImageDraw

    if not title.strip():
        raise ToolError("What is the title?")
    kind = kind if kind in SIZES else "book"
    top, bottom, ink = PALETTES.get(palette, PALETTES["carnival"])
    w, h = SIZES[kind]
    img = Image.new("RGB", (w, h))
    px = ImageDraw.Draw(img)
    for y in range(h):  # the gradient, top to bottom
        t = y / max(1, h - 1)
        px.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    d = ImageDraw.Draw(img)
    margin = int(w * 0.08)
    box_w = w - 2 * margin
    title_h = int(h * (0.42 if kind in ("book", "story") else 0.5))
    font, lines = _fit(d, title.strip(), box_w, title_h, int(h * 0.12))
    size = font.size if hasattr(font, "size") else 40
    y = int(h * (0.18 if kind in ("book", "story") else 0.16))
    for line in lines:  # a soft shadow, then the title, centred
        x = (w - d.textlength(line, font=font)) / 2
        d.text((x + size * 0.04, y + size * 0.04), line, font=font, fill=(0, 0, 0))
        d.text((x, y), line, font=font, fill=ink)
        y += int(size * 1.15)
    if subtitle.strip():
        sf, slines = _fit(d, subtitle.strip(), box_w, int(h * 0.14), int(size * 0.42))
        y += int(size * 0.3)
        for line in slines:
            d.text(((w - d.textlength(line, font=sf)) / 2, y), line, font=sf, fill=ink)
            y += int(sf.size * 1.2) if hasattr(sf, "size") else 30
    if author.strip():
        af, alines = _fit(d, author.strip().upper(), box_w, int(h * 0.08), int(h * 0.045))
        ay = h - margin - int((af.size if hasattr(af, "size") else 30) * 1.2) * len(alines)
        for line in alines:
            d.text(((w - d.textlength(line, font=af)) / 2, ay), line, font=af, fill=ink)
            ay += int((af.size if hasattr(af, "size") else 30) * 1.2)
    return img


def build_cover_tools() -> dict[str, Tool]:
    s = {"type": "string"}

    async def cover(a):
        kind = str(a.get("kind") or "book").lower()
        img = make_cover(str(a.get("title") or ""), kind, str(a.get("subtitle") or ""), str(a.get("author") or ""),
                         str(a.get("palette") or "carnival").lower())
        name = re.sub(r"[^\w -]", "", str(a.get("title")))[:50].strip() or "cover"
        p = builtin.inside(f"Studio/Covers/{datetime.now():%Y-%m-%d} {name} {kind}.png")
        p.parent.mkdir(parents=True, exist_ok=True)
        img.save(p, "PNG", optimize=True)
        return ToolResult(True, f"Saved as Studio/Covers/{p.name} ({img.width}×{img.height}, {kind}).")

    return {
        "cover_make": Tool("cover_make", "Make a simple cover or thumbnail as a picture: a book cover, a YouTube "
                           "thumbnail, a square post, a podcast cover or a story, with a title, subtitle and author.",
                           _obj({"title": s, "subtitle": s, "author": s,
                                 "kind": {"type": "string", "enum": list(SIZES)},
                                 "palette": {"type": "string", "enum": list(PALETTES)}}, ["title"]),
                           lambda a: Risk.WRITE, cover),
    }
