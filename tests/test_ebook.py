"""The ebook builder: a real EPUB 3, checked against the standard's main rules."""

from __future__ import annotations

import asyncio
import io
import xml.etree.ElementTree as ET
import zipfile

import pytest

from atlas import builtin
from atlas.ebook import build_ebook_tools, build_epub
from atlas.tools import ToolError

BOOK = """# The Market
It was **early**, and the vendors were setting up.

Ana walked between the stalls & smiled at *everyone*.

Chapter 2: Rain
Then the rain came down hard <it said nothing>.
"""
OPF = "{http://www.idpf.org/2007/opf}"


def check_epub(data: bytes) -> dict:
    z = zipfile.ZipFile(io.BytesIO(data))
    first = z.infolist()[0]
    assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
    assert z.read("mimetype") == b"application/epub+zip"
    container = ET.fromstring(z.read("META-INF/container.xml"))
    opf_path = container.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile").get("full-path")
    opf = ET.fromstring(z.read(opf_path))
    base = opf_path.rsplit("/", 1)[0] + "/"
    manifest = {i.get("id"): i for i in opf.find(f"{OPF}manifest")}
    for item in manifest.values():  # every file the book lists is there, and every page is well-formed XML
        data_ = z.read(base + item.get("href"))
        if item.get("media-type") == "application/xhtml+xml":
            ET.fromstring(data_)
    spine = [i.get("idref") for i in opf.find(f"{OPF}spine")]
    assert all(s in manifest for s in spine)
    assert any("nav" in (i.get("properties") or "") for i in manifest.values())
    meta = opf.find(f"{OPF}metadata")
    dc = "{http://purl.org/dc/elements/1.1/}"
    return {"title": meta.find(f"{dc}title").text, "author": meta.find(f"{dc}creator").text, "spine": spine,
            "cover": any("cover-image" in (i.get("properties") or "") for i in manifest.values()), "zip": z, "base": base}


def test_a_valid_epub_with_chapters_and_safe_text():
    book = check_epub(build_epub("The Salt Road", "D. King", BOOK))
    assert book["title"] == "The Salt Road" and book["author"] == "D. King" and book["spine"] == ["c1", "c2"]
    page = book["zip"].read(book["base"] + "chapter-001.xhtml").decode()
    assert "<strong>early</strong>" in page and "<em>everyone</em>" in page and "&amp; smiled" in page
    assert "&lt;it said nothing&gt;" in book["zip"].read(book["base"] + "chapter-002.xhtml").decode()  # text, not tags
    toc = book["zip"].read(book["base"] + "nav.xhtml").decode()
    assert "The Market" in toc and "Chapter 2: Rain" in toc
    with pytest.raises(ToolError, match="called"):
        build_epub(" ", "x", BOOK)


def test_the_tool_with_a_cover(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "manuscript.md").write_text(BOOK, encoding="utf-8")
    tool = build_ebook_tools()["ebook_make"]
    assert tool.risk({}).value == "write"
    out = asyncio.run(tool.run({"source": "manuscript.md", "title": "The Salt Road", "author": "D. King", "cover": "make"})).output
    assert out.startswith("Saved as Studio/Ebooks/The Salt Road.epub (2 chapters, with a cover")
    book = check_epub((builtin.workspace() / "Studio" / "Ebooks" / "The Salt Road.epub").read_bytes())
    assert book["cover"] and book["spine"][0] == "cover"
    with pytest.raises(ToolError, match="must be a .png"):
        asyncio.run(tool.run({"text": BOOK, "title": "X", "cover": "manuscript.md"}))


def test_the_prepublish_checklist():
    from atlas.ebook import prepublish

    text = ("# Chapter 1\nIt was was early [character name here]. TODO: fix the ending .\n"
            "\"Morning,\" she said. “Morning,” he said.\n# Chapter 3\nThe end, as cited [1].\n")
    r = prepublish(text)
    joined = "\n".join(r["problems"])
    assert "line 2: left to fill in: '[character name here]'" in joined and "'TODO'" in joined
    assert "line 2: a doubled word: 'was was'" in joined and "line 2: a space before punctuation" in joined
    assert "chapter numbering jumps from 1 to 3" in joined and "mixed quotation marks" in joined
    assert "[1]" not in joined  # a citation is not a placeholder
    assert prepublish("# Chapter 1\nA clean page. It reads well.\n")["problems"] == []
