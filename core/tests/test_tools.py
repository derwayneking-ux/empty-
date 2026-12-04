import pytest

from atlas_core.security import Risk
from atlas_core.tools import ToolError, build_tools


@pytest.fixture
def tools(settings):
    return build_tools(settings)


async def test_write_read_list_search(tools, settings):
    r = await tools["fs_write"].run({"path": "notes/plan.txt", "content": "alpha beta"})
    assert r.ok and r.data["verified"]
    assert (settings.workspace / "notes/plan.txt").read_text() == "alpha beta"
    r = await tools["fs_read"].run({"path": "notes/plan.txt"})
    assert "alpha beta" in r.output and r.output.startswith("<untrusted_content")
    r = await tools["fs_list"].run({"path": "notes"})
    assert "plan.txt" in r.output
    r = await tools["fs_search"].run({"root": ".", "contains": "beta"})
    assert r.data["matches"] and r.data["matches"][0].endswith("plan.txt")


async def test_no_silent_overwrite(tools):
    await tools["fs_write"].run({"path": "a.txt", "content": "1"})
    with pytest.raises(ToolError):
        await tools["fs_write"].run({"path": "a.txt", "content": "2"})
    assert tools["fs_write"].risk({"path": "a.txt", "content": "2", "overwrite": True}) == Risk.DESTRUCTIVE
    assert tools["fs_write"].risk({"path": "b.txt", "content": "2"}) == Risk.WRITE


async def test_sandbox(tools, settings, tmp_path):
    with pytest.raises(ToolError, match="workspace"):
        await tools["fs_write"].run({"path": str(tmp_path / "outside.txt"), "content": "x"})
    with pytest.raises(ToolError, match="workspace"):
        await tools["fs_write"].run({"path": "../escape.txt", "content": "x"})
    secret_dir = tmp_path / ".ssh"
    secret_dir.mkdir()
    (secret_dir / "id_rsa").write_text("PRIVATE")
    with pytest.raises(ToolError, match="credentials"):
        await tools["fs_read"].run({"path": str(secret_dir / "id_rsa")})
    (tmp_path / ".env").write_text("GROQ_API_KEY=x")
    with pytest.raises(ToolError, match="credentials"):
        await tools["fs_read"].run({"path": str(tmp_path / ".env")})
    with pytest.raises(ToolError, match="outside"):
        await tools["fs_read"].run({"path": "/etc/hostname"})
    with pytest.raises(ToolError, match="private data"):
        await tools["fs_list"].run({"path": str(settings.data_dir)})


async def test_delete_verifies(tools, settings):
    await tools["fs_write"].run({"path": "gone.txt", "content": "x"})
    r = await tools["fs_delete"].run({"path": "gone.txt"})
    assert r.ok and not (settings.workspace / "gone.txt").exists()
    with pytest.raises(ToolError):
        await tools["fs_delete"].run({"path": "."})


async def test_shell_and_system(tools, settings):
    (settings.workspace / "f.txt").write_text("x")
    r = await tools["shell_run"].run({"command": "ls"})
    assert r.ok and "f.txt" in r.output
    r = await tools["system_info"].run({})
    assert r.ok and r.data["cpu_count"] >= 1
    r = await tools["current_time"].run({})
    assert r.ok and "T" in r.output
