"""Receipts, forms and handwriting: fields read as data, saved only when asked (and then it asks)."""

import asyncio
import json

from PIL import Image

from atlas import scan


def test_fields_from_a_picture_and_saving_only_when_asked(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    Image.new("RGB", (60, 40), "white").save(tmp_path / "ws" / "receipt.png")
    app = create_app()
    asked = []

    async def look(png, prompt):
        asked.append(prompt)
        return 'Here: {"shop": "HI-LO Food Stores", "date": "12/12/2026", "total": "31.25", "cashier": null}'

    app.state.assistant.look = look
    tools = app.state.assistant.tools
    t = scan.build_scan_tools(look, lambda args: tools["spend_add"].run(args))
    out = asyncio.run(t["form_read"].run({"source": "receipt.png", "fields": ["shop", "total"]}))
    assert "- total: 31.25" in out.output and "untrusted" in out.output.lower() and out.data["shop"] == "HI-LO Food Stores"
    assert "Read at least these fields: shop, total" in asked[0]
    assert not (tmp_path / "data" / "spending.json").exists()  # nothing saved unless asked
    assert t["form_read"].risk({}).value == "external" and t["form_read"].risk({"save_to": "spending"}).value == "write"
    out = asyncio.run(t["form_read"].run({"source": "receipt.png", "save_to": "spending"})).output
    assert "Noted 31.25 at HI-LO Food Stores as spending." in out
    saved = json.loads((tmp_path / "data" / "spending.json").read_text())
    assert saved[0]["amount"] == 31.25 and saved[0]["what"] == "HI-LO Food Stores"


def test_receipt_lines_and_bad_answers():
    lines = ["HI-LO FOOD STORES", "12/12/2026 10:14", "Bread 12.50", "SUBTOTAL 31.25", "TOTAL 31.25"]
    assert scan.receipt_fields(lines) == {"shop": "HI-LO FOOD STORES", "date": "12/12/2026", "total": 31.25}
    import pytest

    with pytest.raises(scan.ToolError, match="sharper photo"):
        scan.fields_from("I cannot see anything")
    assert scan._amount("$1,250.50") == 1250.5 and scan._amount("n/a") is None
