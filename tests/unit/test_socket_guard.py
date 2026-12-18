"""Non-network tests must not be able to open sockets (AGENTS.md, Fixtures & IO)."""

from __future__ import annotations

import socket

import pytest
from pytest_socket import SocketBlockedError


# pytest-socket warns on every blocked attempt; here the attempt is the point.
@pytest.mark.filterwarnings("ignore:A test tried to use socket:UserWarning")
def test_sockets_are_blocked_without_network_marker() -> None:
    with pytest.raises(SocketBlockedError):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)
