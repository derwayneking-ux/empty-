"""Repair: damaged data put back from the backup (the damaged copy kept), leftovers cleared, nothing of yours lost."""

import json
import zipfile

from atlas.repair import repair


def test_repair_restores_damaged_files_and_clears_leftovers(tmp_path):
    d = tmp_path / "data"
    (d / "backups").mkdir(parents=True)
    (d / "settings.json").write_text('{"call_me": "boss", "keys": {', encoding="utf-8")  # cut off mid-write
    (d / "memory.json").write_text("not json at all", encoding="utf-8")
    (d / "contacts.json").write_text('[{"name": "Sam"}]', encoding="utf-8")  # fine: left alone
    with zipfile.ZipFile(d / "backups" / "atlas-2026-12-14.zip", "w") as z:
        z.writestr("settings.json", json.dumps({"call_me": "boss"}))
    with zipfile.ZipFile(d / "backups" / "atlas-2026-12-01.zip", "w") as z:
        z.writestr("settings.json", json.dumps({"call_me": "older"}))
    (d / "port.txt").write_text("8765")
    (d / "starts.json").write_text('{"failed": 3}')
    (d / "window").mkdir()
    lines = repair(d)
    assert json.loads((d / "settings.json").read_text())["call_me"] == "boss"   # the newest good backup
    assert not (d / "memory.json").exists()                                      # no backup: set aside
    assert len(list((d / "repair").glob("*.damaged"))) == 2                       # never deleted
    assert json.loads((d / "contacts.json").read_text()) == [{"name": "Sam"}]
    assert not (d / "port.txt").exists() and not (d / "starts.json").exists() and not (d / "window").exists()
    assert any(x.startswith("settings.json was damaged: put back") for x in lines)
    assert lines[-1].startswith("Your documents, memory, keys and settings were not removed")


def test_nothing_to_fix_and_never_while_running(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    (d / "settings.json").write_text("{}")
    assert repair(d)[1] == "Nothing was damaged."
    assert repair(d, running=True)[0].startswith("Atlas is running: stop it first")


def test_the_command_line(tmp_path, monkeypatch, capsys):
    from atlas import launcher

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(launcher, "running_port", lambda: None)
    monkeypatch.setattr(launcher, "_log_to_file", lambda: tmp_path / "log")
    launcher.main(["--repair"])
    assert "Atlas's folder can be written to." in capsys.readouterr().out


def test_atlas_cli_gets_what_atlas_printed(tmp_path, monkeypatch):
    import sys

    from atlas import launcher

    out = tmp_path / "out.txt"
    monkeypatch.setenv("ATLAS_CLI_OUT", str(out))
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    launcher.main(["--version"])
    sys.stdout.flush()
    from atlas import __version__
    assert out.read_text(encoding="utf-8").strip() == __version__
