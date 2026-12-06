"""The data analyst (Atlas's own arithmetic) and reading a document into memory."""

from __future__ import annotations

import asyncio
import json

import pytest

from atlas.analyst import build_analyst_tools, load_table, profile
from atlas.builtin import Memory
from atlas.tools import ToolError

CSV = "Date,Item,Category,Amount\n2026-12-01,Doubles,food,12\n2026-12-01,Maxi taxi,transport,8\n" \
      "2026-12-02,Roti,food,25.50\n2026-12-03,T&TEC bill,bills,310\n2026-12-03,Doubles,food,12\n2026-12-04,,food,\n"


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "spend.csv").write_text(CSV, encoding="utf-8")
    return tmp_path


def test_columns_totals_and_groups(ws):
    p = profile(load_table("spend.csv"), group_by="Category")
    amount = next(c for c in p["columns"] if c["name"] == "Amount")
    assert p["rows"] == 6 and amount["kind"] == "number" and amount["total"] == 367.5 and amount["largest"] == 310
    assert amount["empty"] == 1
    item = next(c for c in p["columns"] if c["name"] == "Item")
    assert item["kind"] == "text" and item["most_common"][0] == ("Doubles", 2)
    assert p["grouped"]["sums"] == [("bills", 310.0), ("food", 49.5), ("transport", 8.0)]
    with pytest.raises(ToolError, match="Columns are"):
        profile(load_table("spend.csv"), group_by="Colour")


def test_a_spreadsheet_too(ws):
    from openpyxl import Workbook

    wb = Workbook()
    ws_ = wb.active
    ws_.append(["Name", "Score"])
    for n, sc in (("Ana", 81), ("Kei", 92), ("Dev", 77)):
        ws_.append([n, sc])
    wb.save(ws / "ws" / "scores.xlsx")
    out = asyncio.run(build_analyst_tools(None, None)["data_analyse"].run({"source": "scores.xlsx"})).output
    assert "Score (numbers, 3 filled): total 250, average 83.33" in out and "not estimated" in out


def test_a_document_into_memory(ws):
    (ws / "ws" / "lease.txt").write_text("The lease starts on 1 January 2027. Rent is 4,500 TTD a month, due on the 5th. "
                                         "The landlord is Mr Baptiste.", encoding="utf-8")
    m = Memory(ws / "memory.json")

    async def ai(system, prompt):
        assert "<untrusted_content" in prompt
        return json.dumps({"facts": ["The lease starts on 1 January 2027.", "Rent is 4,500 TTD a month, due on the 5th."]})

    out = asyncio.run(build_analyst_tools(m, ai)["doc_remember"].run({"source": "lease.txt"})).output
    assert out.startswith("Remembered 2 fact(s) from lease.txt")
    facts = m.all()
    assert facts[0]["category"] == "from lease.txt" and facts[1]["source"] == "document lease.txt"
