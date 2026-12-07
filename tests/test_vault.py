"""The notes app (an Obsidian vault or any folder of Markdown notes): search, read, add; never outside the folder,
never replacing or deleting a note."""

import asyncio
import os
import time

import pytest

from atlas import vault
from atlas.tools import ToolError


def _vault(tmp_path):
    v = tmp_path / "Vault"
    (v / "Projects").mkdir(parents=True)
    (v / ".obsidian").mkdir()
    (v / "Projects" / "Atlas.md").write_text("# Atlas\nShip the installer #todo\nSee [[Roadmap]] and [[Ideas|my ideas]]\n")
    (v / "Recipes.md").write_text("Pelau: rice, pigeon peas, chicken\nCallaloo\n")
    (v / ".obsidian" / "secret.md").write_text("pelau config")  # hidden: never searched
    (v / "picture.png").write_bytes(b"\x89PNG pelau")
    return v


def _tools(v):
    return vault.build_vault_tools(lambda: str(v))


def test_search_read_and_add(tmp_path):
    v = _vault(tmp_path)
    t = _tools(v)
    found = asyncio.run(t["notes_search"].run({"query": "pelau"})).output
    assert "Recipes.md: Pelau: rice" in found and "secret" not in found and "picture" not in found
    assert "Projects/Atlas.md" in asyncio.run(t["notes_search"].run({"query": "#todo installer"})).output
    read = asyncio.run(t["notes_read"].run({"name": "atlas"})).output  # by title, anywhere in the vault
    assert "Ship the installer" in read and "Links to: Ideas, Roadmap" in read
    out = asyncio.run(t["notes_add"].run({"name": "Recipes", "text": "- Doubles"})).output
    assert out == "Added to Recipes.md in your notes."
    assert (v / "Recipes.md").read_text().endswith("Callaloo\n- Doubles\n")  # added at the end, nothing replaced
    out = asyncio.run(t["notes_add"].run({"name": "today", "text": "Called the bank"})).output
    assert out == f"Started {time.strftime('%Y-%m-%d')}.md in your notes."
    assert t["notes_add"].risk({}).value == "write" and t["notes_read"].risk({}).value == "personal"


def test_never_outside_the_folder(tmp_path):
    v = _vault(tmp_path)
    (tmp_path / "outside.md").write_text("private")
    t = _tools(v)
    for bad in ("../outside", "Projects/../../outside", ".obsidian/secret", "Projects/.trash/x"):
        with pytest.raises(ToolError):
            asyncio.run(t["notes_add"].run({"name": bad, "text": "x"}))
    asyncio.run(t["notes_add"].run({"name": "/etc/passwd", "text": "x"}))  # a leading slash still means in the vault
    assert (v / "etc" / "passwd.md").is_file() and (tmp_path / "outside.md").read_text() == "private"
    if hasattr(os, "symlink"):
        try:
            (v / "link.md").symlink_to(tmp_path / "outside.md")
        except OSError:
            return
        assert "link" not in asyncio.run(t["notes_search"].run({"query": "private"})).output


def test_the_folder_must_be_a_real_notes_folder(tmp_path):
    with pytest.raises(ToolError, match="existing folder"):
        vault.check_folder(str(tmp_path / "nope"))
    with pytest.raises(ToolError, match="whole drive"):
        vault.check_folder(os.path.abspath(os.sep))
    with pytest.raises(ToolError, match="No notes folder"):
        asyncio.run(vault.build_vault_tools(lambda: "")["notes_search"].run({"query": "x"}))


def test_settings_take_a_notes_folder(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    v = _vault(tmp_path)
    h = {"x-atlas-client": "1"}
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/settings", json={"notes_folder": str(tmp_path / "missing")}, headers=h).status_code == 400
        assert c.post("/api/settings", json={"notes_folder": str(v)}, headers=h).status_code == 200
        assert c.get("/api/settings", headers=h).json()["notes_folder"] == str(v.resolve())
        assert c.post("/api/settings", json={"notes_folder": ""}, headers=h).json()["notes_folder"] == ""
