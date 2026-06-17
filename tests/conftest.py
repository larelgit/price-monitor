"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures_dir() -> Path:
    """Absolute path to the saved-HTML fixtures directory."""

    return FIXTURES_DIR


def load_fixture(name: str) -> str:
    """Read a saved HTML fixture by file name."""

    return (FIXTURES_DIR / name).read_text(encoding="utf-8")
