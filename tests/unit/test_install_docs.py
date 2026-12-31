"""The install commands and the changelog cover the current version (TP-73, TP-74)."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def current_version() -> str:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return str(pyproject["project"]["version"])


@pytest.mark.parametrize("name", ["README.md", "docs/install.md"])
def test_install_commands_name_the_current_version(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    versions = re.findall(r"/archive/refs/tags/v(\S+)\.zip", text)
    versions += re.findall(r"prints `varstar-preflight (\S+)`", text)
    assert versions
    assert set(versions) == {current_version()}


def test_changelog_starts_with_the_current_version() -> None:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    versions = re.findall(r"^## (\S+) \(\d{4}-\d{2}-\d{2}\)$", text, re.MULTILINE)
    assert versions[0] == current_version()
