"""network_check, find_duplicates, compare_documents. REAL files on disk; the network check runs for real and
only its explanation logic is fed fixed rows (this sandbox's network is restricted)."""

from __future__ import annotations

import pytest

from atlas_core.config import Settings
from atlas_core.tools.insight import build_insight_tools, compare, explain_network
from atlas_core.toolpick import groups_for


def _s(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    return Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "data"), "ASSISTANT_WORKSPACE": str(ws),
                              "ASSISTANT_READ_ROOTS": str(tmp_path)}), ws


@pytest.mark.asyncio
async def test_find_duplicates_previews_identical_files_only(tmp_path):
    s, ws = _s(tmp_path)
    (ws / "a").mkdir()
    (ws / "a" / "photo.jpg").write_bytes(b"x" * 5000)
    (ws / "photo (1).jpg").write_bytes(b"x" * 5000)
    (ws / "other.jpg").write_bytes(b"y" * 5000)  # same size, different content
    (ws / "small.txt").write_text("hi")
    r = await build_insight_tools(s)["find_duplicates"].run({"folder": str(ws)})
    assert r.ok and r.data["preview"] and len(r.data["groups"]) == 1
    g = r.data["groups"][0]
    assert len(g["copies"]) == 1 and "other.jpg" not in g["keep"] + "".join(g["copies"])
    assert (ws / "photo (1).jpg").exists() and (ws / "a" / "photo.jpg").exists()  # nothing deleted
    with pytest.raises(Exception, match="private data folder"):
        s.data_dir.mkdir(parents=True, exist_ok=True)
        await build_insight_tools(s)["find_duplicates"].run({"folder": str(s.data_dir)})


@pytest.mark.asyncio
async def test_compare_documents_lists_what_changed(tmp_path):
    s, ws = _s(tmp_path)
    (ws / "v1.txt").write_text("Rent: 4,500 TTD a month.\nLease ends 31 March 2027.\nPets allowed.\n")
    (ws / "v2.txt").write_text("Rent: 4,800 TTD a month.\nLease ends 31 March 2027.\nNo smoking.\n")
    r = await build_insight_tools(s)["compare_documents"].run({"first": str(ws / "v1.txt"), "second": str(ws / "v2.txt")})
    assert '"Rent: 4,500 TTD a month." -> "Rent: 4,800 TTD a month."' in r.output
    assert "Pets allowed" in r.output and "No smoking" in r.output
    assert compare("same\n", "same\n\n", "a", "b")[1]["similarity"] == 100


def test_network_explanation_names_the_cause():
    rows = [{"name": "Internet (Google)", "host": "www.google.com", "dns_ms": 12, "https_ms": 80, "status": 200},
            {"name": "Groq", "host": "api.groq.com", "problem": "the connection timed out (a firewall, or a very slow network)"}]
    text = explain_network(rows, None)
    assert "internet works, but some services" in text and "Groq: the connection timed out" in text
    assert "looks down" in explain_network([{"name": "x", "host": "h", "problem": "p"}], None)


@pytest.mark.asyncio
async def test_network_check_runs_for_real(tmp_path):
    """REAL network attempt. In this sandbox most hosts are blocked; the check must still answer with a cause."""
    s, _ = _s(tmp_path)
    r = await build_insight_tools(s)["network_check"].run({})
    assert len(r.data["hosts"]) == 5 and all(("problem" in h) or ("https_ms" in h) for h in r.data["hosts"])


def test_requests_reach_the_right_groups():
    assert "system" in groups_for("is my internet working") and "system" in groups_for("why can't you reach groq")
    assert "files" in groups_for("find duplicate files in downloads")
