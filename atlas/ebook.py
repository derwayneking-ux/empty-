"""The ebook builder: a manuscript becomes an EPUB 3 book (what Apple Books, Google Play Books, Kobo and Kindle's
Send to Kindle take), with chapters, a table of contents, the author and a cover. Made on the computer, with no
service: an EPUB is a zip of XHTML pages and a few XML files, written here by hand to the standard.

Chapters start at "# " headings or "Chapter ..." lines; **bold** and *italic* are kept; blank lines make paragraphs.
"""

from __future__ import annotations

import html
import io
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import builtin
from .audiobook import chapters
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj


def _inline(text: str) -> str:
    t = html.escape(text, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"<em>\1</em>", t)
    return t


def _xhtml(title: str, body: str, lang: str) -> str:
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    inner = "\n".join(f"<p>{_inline(' '.join(p.split()))}</p>" for p in paras)
    return (f'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{lang}" '
            f'xml:lang="{lang}">\n<head><meta charset="utf-8"/><title>{html.escape(title)}</title>'
            f'<link rel="stylesheet" type="text/css" href="style.css"/></head>\n'
            f'<body><section epub:type="chapter"><h1>{html.escape(title)}</h1>\n{inner}\n</section></body>\n</html>\n')


CSS = ("body { font-family: serif; line-height: 1.5; margin: 0 5%; }\nh1 { text-align: center; margin: 2em 0 1em; }\n"
       "p { text-indent: 1.2em; margin: 0 0 0.4em; }\n.cover { text-align: center; margin: 0; }\n"
       ".cover img { max-width: 100%; max-height: 100%; }\n")


def build_epub(title: str, author: str, text: str, lang: str = "en", cover_png: bytes | None = None) -> bytes:
    if not title.strip():
        raise ToolError("What is the book called?")
    parts = chapters(text)
    if not parts or not any(b.strip() for _, b in parts):
        raise ToolError("The manuscript is empty.")
    book_id = f"urn:uuid:{uuid.uuid4()}"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lang = lang if re.fullmatch(r"[a-z]{2,3}(-[A-Za-z]{2,4})?", lang or "") else "en"
    items, spine, nav = [], [], []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip")  # first and uncompressed, as the standard says
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0" encoding="utf-8"?>\n<container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile '
                   'full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>\n',
                   zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/style.css", CSS, zipfile.ZIP_DEFLATED)
        items.append('<item id="css" href="style.css" media-type="text/css"/>')
        if cover_png:
            z.writestr("OEBPS/cover.png", cover_png, zipfile.ZIP_DEFLATED)
            z.writestr("OEBPS/cover.xhtml",
                       f'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" '
                       f'lang="{lang}"><head><meta charset="utf-8"/><title>Cover</title><link rel="stylesheet" '
                       f'type="text/css" href="style.css"/></head><body><div class="cover"><img src="cover.png" '
                       f'alt="{html.escape(title)}"/></div></body></html>\n', zipfile.ZIP_DEFLATED)
            items += ['<item id="cover-image" href="cover.png" media-type="image/png" properties="cover-image"/>',
                      '<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>']
            spine.append('<itemref idref="cover" linear="no"/>')
        for n, (name, body) in enumerate(parts, 1):
            href = f"chapter-{n:03d}.xhtml"
            z.writestr(f"OEBPS/{href}", _xhtml(name, body, lang), zipfile.ZIP_DEFLATED)
            items.append(f'<item id="c{n}" href="{href}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{n}"/>')
            nav.append(f'<li><a href="{href}">{html.escape(name)}</a></li>')
        z.writestr("OEBPS/nav.xhtml",
                   f'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" '
                   f'xmlns:epub="http://www.idpf.org/2007/ops" lang="{lang}"><head><meta charset="utf-8"/><title>Contents'
                   f'</title></head><body><nav epub:type="toc" id="toc"><h1>Contents</h1><ol>{"".join(nav)}</ol></nav>'
                   f'</body></html>\n', zipfile.ZIP_DEFLATED)
        items.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
        opf = (f'<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
               f'unique-identifier="bookid" xml:lang="{lang}"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
               f'<dc:identifier id="bookid">{book_id}</dc:identifier><dc:title>{html.escape(title)}</dc:title>'
               f'<dc:creator>{html.escape(author or "Unknown")}</dc:creator><dc:language>{lang}</dc:language>'
               f'<meta property="dcterms:modified">{now}</meta></metadata><manifest>{"".join(items)}</manifest>'
               f'<spine>{"".join(spine)}</spine></package>\n')
        z.writestr("OEBPS/content.opf", opf, zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def build_ebook_tools() -> dict[str, Tool]:
    s = {"type": "string"}

    async def make(a):
        src = str(a.get("source") or "").strip()
        if src:
            from .productivity import read_document

            text, label = read_document(src, 3_000_000), Path(src).stem
        else:
            text, label = str(a.get("text") or ""), str(a.get("title") or "Book")
        title = " ".join(str(a.get("title") or label).split())[:200]
        author = " ".join(str(a.get("author") or "").split())[:120]
        cover = None
        cov = str(a.get("cover") or "").strip()
        if cov.lower() in ("make", "yes", "auto", "true"):
            from .covers import make_cover

            img = make_cover(title, "book", "", author, str(a.get("palette") or "ocean"))
            out = io.BytesIO()
            img.save(out, "PNG", optimize=True)
            cover = out.getvalue()
        elif cov:
            p = builtin.inside(cov)
            if not p.is_file() or p.suffix.lower() != ".png":
                raise ToolError("The cover must be a .png picture in Atlas's folder (or say 'make' to make one).")
            cover = p.read_bytes()
        data = build_epub(title, author, text, str(a.get("language") or "en"), cover)
        name = re.sub(r"[^\w -]", "", title)[:60].strip() or "book"
        f = builtin.inside(f"Studio/Ebooks/{name}.epub")
        f.parent.mkdir(parents=True, exist_ok=True)
        before = builtin.before_write(f)
        f.write_bytes(data)
        n = len(chapters(text))
        return ToolResult(True, f"Saved as Studio/Ebooks/{f.name} ({n} chapter{'s' if n != 1 else ''}"
                          + (", with a cover" if cover else "") + f", {len(data) // 1024} KB). It opens in Apple Books, "
                          "Google Play Books and Kobo, and Send to Kindle takes it."
                          + (" The previous version was kept." if before else ""))

    return {
        "ebook_make": Tool("ebook_make", "Turn a manuscript (a document in Atlas's folder, or text) into an EPUB ebook "
                           "with chapters, a table of contents, the author and a cover ('make' for one made by Atlas, "
                           "or a .png in Atlas's folder).",
                           _obj({"source": s, "text": s, "title": s, "author": s, "cover": s, "language": s,
                                 "palette": s}, []), lambda a: Risk.WRITE, make),
    }


# --------------------------------------------------------------------------- the pre-publish checklist

PLACEHOLDERS = re.compile(r"\[(?:[^\]]{0,40})\]|\b(?:TODO|TK|TBD|FIXME|XXX)\b|lorem ipsum", re.I)


def prepublish(text: str) -> dict:
    """Plain checks before a manuscript goes out: what is left to fill in, doubled words, numbering, quotes, long
    sentences. Each problem with its line number."""
    lines = text.replace("\r\n", "\n").split("\n")
    problems: list[str] = []
    for n, line in enumerate(lines, 1):
        for m in PLACEHOLDERS.finditer(line):
            if not re.fullmatch(r"\[\d+\]", m.group()):  # [1] citations are fine
                problems.append(f"line {n}: left to fill in: {m.group()!r}")
        for m in re.finditer(r"\b(\w+)\s+\1\b", line, re.I):
            if m.group(1).lower() not in ("had", "that", "is", "do", "no", "very", "so", "bye", "ha", "knock"):
                problems.append(f"line {n}: a doubled word: {m.group()!r}")
        if re.search(r"\s[,.;:!?](?!\.)", line) and not line.lstrip().startswith(("-", "*", ".")):
            problems.append(f"line {n}: a space before punctuation")
    numbers = [int(m.group(1)) for ln in lines if (m := re.match(r"^\s*(?:#+\s*)?chapter\s+(\d+)\b", ln, re.I))]
    for a, b in zip(numbers, numbers[1:]):
        if b != a + 1:
            problems.append(f"chapter numbering jumps from {a} to {b}")
    straight, curly = text.count('"'), text.count("“") + text.count("”")
    if straight and curly:
        problems.append(f"mixed quotation marks: {straight} straight and {curly} curly")
    sentences = re.split(r"(?<=[.!?])\s+", " ".join(lines))
    long = [s for s in sentences if len(s.split()) > 60]
    if long:
        problems.append(f"{len(long)} sentence(s) over 60 words, the first: {long[0][:80]!r}…")
    words = len(text.split())
    return {"words": words, "chapters": len(chapters(text)), "minutes_to_read": max(1, round(words / 230)),
            "problems": problems}


def build_prepublish_tools() -> dict[str, Tool]:
    async def check(a):
        src = str(a.get("source") or "").strip()
        if src:
            from .productivity import read_document

            text = read_document(src, 3_000_000)
        else:
            text = str(a.get("text") or "")
        if not text.strip():
            raise ToolError("Give the manuscript: a document in Atlas's folder, or its text.")
        r = prepublish(text)
        head = f"{r['words']:,} words, {r['chapters']} chapter(s), about {r['minutes_to_read']} minutes to read."
        if not r["problems"]:
            return ToolResult(True, head + "\nNothing to fix found by the checklist (read it once more yourself).")
        return ToolResult(True, head + f"\n{len(r['problems'])} thing(s) to look at:\n"
                          + "\n".join(f"- {p}" for p in r["problems"][:60]))

    return {
        "prepublish_check": Tool("prepublish_check", "Check a manuscript before publishing: placeholders left, doubled "
                                 "words, chapter numbering, mixed quotes, very long sentences, word count.",
                                 _obj({"source": {"type": "string"}, "text": {"type": "string"}}, []),
                                 lambda a: Risk.READ, check),
    }
