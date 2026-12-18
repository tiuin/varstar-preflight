"""Shared pytest setup.

Sockets are disabled for every test (``--disable-socket`` in pyproject.toml);
tests marked ``network`` get them back so live API checks can run when opted in.
"""

from __future__ import annotations

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if item.get_closest_marker("network"):
            item.add_marker(pytest.mark.enable_socket)
