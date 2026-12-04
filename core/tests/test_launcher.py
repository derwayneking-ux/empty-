"""The packaged-app launcher: settings file handling (no keys in the program)."""

import os

from atlas_core.launcher import load_settings, parse_env


def test_parse_env_handles_comments_quotes_and_blanks():
    text = "# comment\nGROQ_API_KEY=abc\nEMPTY=\nQUOTED=\"two words\"\n  SPACED = x \nnot a line\nBAD-KEY=1\n"
    assert parse_env(text) == {"GROQ_API_KEY": "abc", "QUOTED": "two words", "SPACED": "x"}


def test_settings_file_created_from_template_and_does_not_override(tmp_path, monkeypatch):
    template = tmp_path / ".env.example"
    template.write_text("ASSISTANT_NAME=Atlas\nGROQ_API_KEY=\n")
    path = tmp_path / "data" / "atlas.env"
    monkeypatch.setenv("ASSISTANT_NAME", "Kept")
    values, created = load_settings(path, template)
    assert created and path.exists() and values == {"ASSISTANT_NAME": "Atlas"}
    assert os.environ["ASSISTANT_NAME"] == "Kept"  # existing environment wins
    path.write_text("ATLAS_TEST_ONLY_VAR=1\n")
    monkeypatch.delenv("ATLAS_TEST_ONLY_VAR", raising=False)
    _, created = load_settings(path, template)
    assert not created and os.environ["ATLAS_TEST_ONLY_VAR"] == "1"
    monkeypatch.delenv("ATLAS_TEST_ONLY_VAR")
