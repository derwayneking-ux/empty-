"""REAL files: what Atlas deletes or overwrites can be put back."""

import pytest

from atlas_core.config import Settings
from atlas_core.safekeep import SafeKeep
from atlas_core.tools import ToolError, build_tools


@pytest.fixture
def tools(tmp_path, monkeypatch):
    monkeypatch.setenv("ASSISTANT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ASSISTANT_WORKSPACE", str(tmp_path / "ws"))
    s = Settings.from_env()
    return build_tools(s), s


async def test_a_deleted_file_can_be_restored(tools):
    t, s = tools
    await t["fs_write"].run({"path": "notes.txt", "content": "keep me"})
    r = await t["fs_delete"].run({"path": "notes.txt"})
    assert r.ok and not (s.workspace / "notes.txt").exists() and "fs_restore" in r.output
    h = await t["fs_history"].run({})
    assert r.data["kept"] in h.output and "deleted" in h.output
    back = await t["fs_restore"].run({"id": r.data["kept"]})
    assert back.ok and (s.workspace / "notes.txt").read_text() == "keep me"
    assert (await t["fs_history"].run({})).data["items"] == []  # a restored deletion leaves the list


async def test_a_deleted_folder_comes_back_whole(tools):
    t, s = tools
    d = s.workspace / "project" / "sub"
    d.mkdir(parents=True)
    (d / "a.txt").write_text("a")
    r = await t["fs_delete"].run({"path": "project"})
    assert not (s.workspace / "project").exists()
    await t["fs_restore"].run({"id": r.data["kept"]})
    assert (d / "a.txt").read_text() == "a"


async def test_overwriting_keeps_the_earlier_version(tools):
    t, s = tools
    await t["fs_write"].run({"path": "plan.md", "content": "version 1"})
    r = await t["fs_write"].run({"path": "plan.md", "content": "version 2", "overwrite": True})
    assert r.data["kept"] and "earlier version is kept" in r.output
    hist = await t["fs_history"].run({"path": str(s.workspace / "plan.md")})
    assert len(hist.data["items"]) == 1
    with pytest.raises(ToolError, match="overwrite=true"):
        await t["fs_restore"].run({"id": r.data["kept"]})  # never replaces silently
    back = await t["fs_restore"].run({"id": r.data["kept"], "overwrite": True})
    assert (s.workspace / "plan.md").read_text() == "version 1"
    assert back.data["replaced"]  # version 2 was kept too, so the restore can be undone
    await t["fs_restore"].run({"id": back.data["replaced"], "overwrite": True})
    assert (s.workspace / "plan.md").read_text() == "version 2"


async def test_restore_needs_approval_only_when_it_replaces(tools):
    t, _ = tools
    from atlas_core.security import Risk
    assert t["fs_restore"].risk({"id": "x"}) == Risk.WRITE
    assert t["fs_restore"].risk({"id": "x", "overwrite": True}) == Risk.DESTRUCTIVE


async def test_kept_copies_cannot_be_read_with_the_file_tools(tools):
    t, s = tools
    await t["fs_write"].run({"path": "secret.txt", "content": "x"})
    await t["fs_delete"].run({"path": "secret.txt"})
    with pytest.raises(ToolError):
        await t["fs_list"].run({"path": str(s.data_dir / "safekeep")})


async def test_unknown_id_is_explained(tools):
    t, _ = tools
    with pytest.raises(ToolError, match="fs_history"):
        await t["fs_restore"].run({"id": "nope"})


def test_old_and_oversized_items_are_dropped_oldest_first(tmp_path):
    keep = SafeKeep(tmp_path / "keep", keep_days=30, max_bytes=25)
    files = []
    for n in range(3):
        f = tmp_path / f"f{n}.txt"
        f.write_text("x" * 10)
        files.append(keep.trash(f))
    ids = [i["id"] for i in keep.list()]
    assert files[0]["id"] not in ids and files[2]["id"] in ids  # 30 bytes > 25: the oldest went
    assert not (tmp_path / "keep" / files[0]["id"]).exists()
    old = SafeKeep(tmp_path / "keep2", keep_days=30)
    g = tmp_path / "g.txt"
    g.write_text("g")
    first = old.trash(g)
    items = old._load()
    items[0]["kept_at"] -= 31 * 86400  # pretend it was kept 31 days ago
    old._save(items)
    h = tmp_path / "h.txt"
    h.write_text("h")
    second = old.trash(h)
    ids = [i["id"] for i in old.list()]
    assert first["id"] not in ids and second["id"] in ids
