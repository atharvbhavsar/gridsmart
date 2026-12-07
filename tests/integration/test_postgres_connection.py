"""Integration tests for PostgreSQL connectivity."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from gridsmart.config import load_settings
from gridsmart.db import check_database_connection, create_db_engine


@pytest.mark.integration
def test_postgres_accepts_connection_and_executes_query() -> None:
    settings = load_settings()
    version_str = check_database_connection(settings.database)
    assert "PostgreSQL" in version_str

    engine = create_db_engine(settings.database)
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1")).scalar_one()
        assert result == 1
    finally:
        engine.dispose()
