from __future__ import annotations

import pytest


@pytest.fixture
def chain(tmp_path, monkeypatch):
    """Run each test in a fresh cwd so data/ and public/ are per-test."""
    monkeypatch.chdir(tmp_path)
    return tmp_path