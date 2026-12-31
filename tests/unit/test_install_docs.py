"""The install commands in the documents name the current version (TP-73)."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("name", ["README.md", "docs/install.md"])
def test_install_commands_name_the_current_version(name: str) -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    text = (ROOT / name).read_text(encoding="utf-8")
    versions = re.findall(r"/archive/refs/tags/v(\S+)\.zip", text)
    versions += re.findall(r"prints `varstar-preflight (\S+)`", text)
    assert versions
    assert set(versions) == {pyproject["project"]["version"]}
