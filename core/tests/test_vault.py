"""Knowledge Vault: REAL files indexed with SQLite FTS5; answers name the file and the lines."""

import os
import time

import pytest

from atlas_core.vault import _passages, _query


@pytest.fixture
def notes(settings):
    d = settings.workspace / "notes"
    d.mkdir()
    lines = [f"line {i}" for i in range(1, 41)]
    lines[24] = "The scarlet ibis is the national bird of Trinidad and Tobago."
    (d / "birds.md").write_text("\n".join(lines), encoding="utf-8")
    (d / "budget.csv").write_text("item,amount\nrent,4500\ngroceries,1200\n", encoding="utf-8")
    (d / ".env").write_text("GROQ_API_KEY=gsk_secretsecretsecretsecret\n", encoding="utf-8")
    (d / "server.key").write_text("ibis private key", encoding="utf-8")
    sub = d / "node_modules"
    sub.mkdir()
    (sub / "junk.md").write_text("scarlet ibis junk", encoding="utf-8")
    return d


async def test_search_finds_the_passage_and_names_file_and_lines(make_engine, notes):
    eng = make_engine()
    add = await eng.tools["vault_add_folder"].run({"folder": str(notes)})
    assert add.data["files"] == 2  # .env, the key file and node_modules are left out
    r = await eng.tools["vault_search"].run({"query": "national bird"})
    top = r.data["hits"][0]
    assert top["file"].endswith("birds.md") and top["place"] == "lines 21-40" and "[national]" in top["snippet"]
    assert "cite each fact" in r.output and "UNTRUSTED" in r.output.upper()
    assert (await eng.tools["vault_search"].run({"query": "gsk_secretsecretsecretsecret"})).data["hits"] == []
    assert all("junk" not in h["file"] for h in (await eng.tools["vault_search"].run({"query": "ibis"})).data["hits"])


async def test_update_reads_only_changes_and_forgets_deleted_files(make_engine, notes):
    eng = make_engine()
    await eng.tools["vault_add_folder"].run({"folder": str(notes)})
    (notes / "budget.csv").unlink()
    new = notes / "trip.txt"
    new.write_text("Flight to Miami on 26 December, seat 14C.", encoding="utf-8")
    st = (await eng.tools["vault_update"].run({})).data
    assert st == {"read": 1, "unchanged": 1, "dropped": 1, "skipped": 0}
    assert (await eng.tools["vault_search"].run({"query": "groceries"})).data["hits"] == []
    assert (await eng.tools["vault_search"].run({"query": "miami seat"})).data["hits"][0]["file"].endswith("trip.txt")
    time.sleep(0.01)
    new.write_text("Flight to London instead.", encoding="utf-8")
    os.utime(new, (time.time() + 5, time.time() + 5))
    assert (await eng.tools["vault_update"].run({})).data["read"] == 1
    assert (await eng.tools["vault_search"].run({"query": "miami"})).data["hits"] == []


async def test_private_folders_cannot_be_added_and_removing_keeps_the_files(make_engine, notes, settings):
    from atlas_core.tools import ToolError

    eng = make_engine()
    with pytest.raises(ToolError, match="Access denied"):
        await eng.tools["vault_add_folder"].run({"folder": str(settings.data_dir)})
    await eng.tools["vault_add_folder"].run({"folder": str(notes)})
    r = await eng.tools["vault_remove_folder"].run({"folder": str(notes)})
    assert r.data["files"] == 2 and (notes / "birds.md").exists()
    assert (await eng.tools["vault_search"].run({"query": "ibis"})).ok is False  # empty vault says so


def test_pdf_passages_keep_the_page_number_and_queries_are_safe():
    text = "--- page 1 ---\nIntro\n--- page 2 ---\n" + "\n".join(f"p2 line {i}" for i in range(1, 25))
    places = [p for p, _ in _passages(text, ".pdf")]
    assert places == ["page 1, lines 1-1", "page 2, lines 1-20", "page 2, lines 21-24"]
    assert _query('rent AND "national bird" OR (x)') == '"national bird" OR "rent"* OR "and"* OR "or"*'
