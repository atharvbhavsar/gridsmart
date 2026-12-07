"""Unit tests for database connection error handling."""

from __future__ import annotations

import socket

import pytest

from gridsmart.config import DatabaseConfig
from gridsmart.db import check_database_connection
from gridsmart.exceptions import DatabaseConnectionError


def _get_unused_localhost_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.unit
def test_unreachable_database_raises_database_connection_error() -> None:
    unused_port = _get_unused_localhost_port()
    cfg = DatabaseConfig(host="127.0.0.1", port=unused_port, name="gridsmart", user="gridsmart")
    with pytest.raises(DatabaseConnectionError, match="Unable to connect to PostgreSQL"):
        check_database_connection(cfg)
