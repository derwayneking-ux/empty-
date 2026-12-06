"""Shared for all tests."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_usage_hooks_left_behind():
    """An app installs counting and limit hooks on every AI call; a test must not inherit another test's."""
    yield
    import os

    from atlas import llm

    llm.HOOKS.update(before=None, after=None, failed=None)
    os.environ.pop("ATLAS_SAFE", None)  # safe mode is set by the launcher directly: never carried to another test
