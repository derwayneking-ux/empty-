"""Research source cards: numbered sources, read versus only seen, and every number traced to a source."""

from __future__ import annotations

import json

import pytest

from atlas_core.reports import Reports, source_cards
from atlas_core.providers.base import LLMResponse

STEPS = [
    {"kind": "tool", "summary": "browser_search ok", "payload": {"ok": True, "arguments": {"query": "trinidad gdp"},
     "output": "1. World Bank data https://data.worldbank.org/country/TT\n2. IMF page https://www.imf.org/en/Countries/TTO"}},
    {"kind": "tool", "summary": "read_link ok", "payload": {"ok": True, "arguments": {"url": "https://data.worldbank.org/country/TT"},
     "output": "Web page: Trinidad and Tobago | Data\n<untrusted_content>GDP 28 billion</untrusted_content>"}},
    {"kind": "tool", "summary": "read_link failed", "payload": {"ok": False, "arguments": {"url": "https://www.imf.org/en/Countries/TTO"},
     "output": "Error: The site answered 403"}},
]


def test_cards_number_sources_and_mark_what_was_read():
    cards = source_cards(STEPS)
    assert [c["n"] for c in cards] == [1, 2]
    wb, imf = cards
    assert wb["read"] and wb["title"] == "Trinidad and Tobago | Data" and wb["site"] == "data.worldbank.org"
    assert not imf["read"] and imf["site"] == "imf.org"  # it failed to open, so it was only seen


class FakeRouter:
    def __init__(self, blocks):
        self.blocks = blocks
        self.sent = ""

    async def complete(self, role, msgs, **kw):
        self.sent = msgs[-1].content
        return LLMResponse(content=json.dumps({"title": "GDP", "summary": "s", "blocks": self.blocks}), tool_calls=[], model="m", provider="x")


@pytest.mark.asyncio
async def test_report_blocks_cite_real_sources_and_flag_unsourced_numbers(tmp_path):
    router = FakeRouter([
        {"kind": "stat", "title": "GDP", "value": "$28bn", "cites": [1]},
        {"kind": "stat", "title": "Growth", "value": "2%", "cites": [9]},  # no source 9
        {"kind": "note", "title": "Context", "text": "Energy matters."},
    ])
    rep = await Reports(tmp_path).build(router, {"id": "run_1", "objective": "gdp", "result": "28bn"}, STEPS)
    assert "[S1] https://data.worldbank.org/country/TT (Trinidad and Tobago | Data)" in router.sent
    assert "(seen in search results only)" in router.sent
    gdp, growth, note = rep["blocks"]
    assert gdp["cites"] == [1] and "unsourced" not in gdp
    assert growth["cites"] == [] and growth["unsourced"] is True
    assert "unsourced" not in note
    assert rep["source_cards"][0]["read"] and rep["sources"][0] == "https://data.worldbank.org/country/TT"
