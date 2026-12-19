"""Shared pytest setup.

Sockets are disabled for every test (``--disable-socket`` in pyproject.toml);
tests marked ``network`` get them back so live API checks can run when opted in.

Every test gets its own empty cache directory, so ``audit()`` without injected
services (the real ones, TP-53) never reads or writes the user's cache or
service-limit state.
"""

from __future__ import annotations

from pathlib import Path

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        help="rewrite tests/golden/reports/ (frozen reports); review the diff",
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if item.get_closest_marker("network"):
            item.add_marker(pytest.mark.enable_socket)


@pytest.fixture(autouse=True)
def isolated_cache_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cache = tmp_path / "varstar-preflight-cache"
    monkeypatch.setenv("VARSTAR_PREFLIGHT_CACHE_DIR", str(cache))
    return cache
