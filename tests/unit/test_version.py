"""Tests for version discipline (R9)."""

import tomllib
from pathlib import Path


def test_version_matches_pyproject():
    """__version__ should match the version in pyproject.toml."""
    from app import __version__

    pyproject_path = Path(__file__).resolve().parent.parent.parent / "pyproject.toml"
    with open(pyproject_path, "rb") as f:
        pyproject_version = tomllib.load(f)["project"]["version"]

    assert __version__ == pyproject_version


def test_version_is_not_fallback():
    """__version__ should not be the fallback '0.0.0' value."""
    from app import __version__

    assert __version__ != "0.0.0"
