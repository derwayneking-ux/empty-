import zipfile

from atlas_core.tools import build_tools


def _pdf(path, text):
    """A one-page PDF with real text, written by hand so the test needs nothing else."""
    stream = f"BT /F1 24 Tf 72 700 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % x for x in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)
    path.write_bytes(out)


async def test_reads_pdf_and_docx(settings):
    tools = build_tools(settings)
    ws = settings.workspace
    _pdf(ws / "q3.pdf", "Revenue grew 12 percent")
    r = await tools["fs_read"].run({"path": str(ws / "q3.pdf")})
    assert r.ok and "Revenue grew 12 percent" in r.output and r.data["pages"] == 1
    with zipfile.ZipFile(ws / "letter.docx", "w") as z:
        z.writestr("word/document.xml", "<w:document><w:body><w:p><w:r><w:t>Dear Ana,</w:t></w:r></w:p><w:p><w:r><w:t>See you Friday.</w:t></w:r></w:p></w:body></w:document>")
    r = await tools["fs_read"].run({"path": str(ws / "letter.docx")})
    assert "Dear Ana," in r.output and "See you Friday." in r.output
