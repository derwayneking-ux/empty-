"""The AI's phone_call tool: it only prepares the call card, never dials."""

import asyncio

import pytest

from atlas_core.contacts import Contacts, build_contact_tools
from atlas_core.db import Database
from atlas_core.security import Risk
from atlas_core.tools import ToolError


@pytest.fixture()
def tools(tmp_path):
    c = Contacts(Database(tmp_path / "t.db"))
    c.save("Mom", "868 555 1234")
    c.save("Sam Lee", "868 555 0001")
    c.save("Sam Roy", "868 555 0002")
    return build_contact_tools(c)


def run(tool, args):
    return asyncio.run(tool.run(args))


def test_contact_gives_card_and_is_read_only(tools):
    t = tools["phone_call"]
    assert t.risk({"who": "Mom"}) == Risk.READ
    r = run(t, {"who": "mom", "purpose": "dinner"})
    assert r.ok and r.data["call_card"] == {"number": "+18685551234", "contact": "Mom", "purpose": "dinner"}
    assert "not dialled" in r.output


def test_number_is_normalised(tools):
    r = run(tools["phone_call"], {"who": "868-555-9999"})
    assert r.ok and r.data["call_card"]["number"] == "+18685559999"


def test_unknown_and_ambiguous(tools):
    r = run(tools["phone_call"], {"who": "Grandma"})
    assert not r.ok and "No number saved" in r.output
    r = run(tools["phone_call"], {"who": "Sam"})
    assert not r.ok and "Several contacts" in r.output
    with pytest.raises(ToolError):
        run(tools["phone_call"], {"who": " "})
