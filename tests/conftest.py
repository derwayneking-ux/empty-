"""Shared for all tests."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_usage_hooks_left_behind():
    """An app installs counting and limit hooks on every AI call; a test must not inherit another test's."""
    yield
    from atlas import llm

    llm.HOOKS.update(before=None, after=None, failed=None)
