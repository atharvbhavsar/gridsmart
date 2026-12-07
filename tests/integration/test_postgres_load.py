"""Integration tests for Alembic migrations and idempotent PostgreSQL loading."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config

from gridsmart.config import load_settings
from gridsmart.db import create_db_engine
from gridsmart.processing.db_loader import load_from_report_files
from gridsmart.processing.transform_config import load_transformation_settings


@pytest.mark.integration
def test_alembic_and_idempotent_postgres_load() -> None:
    app_settings = load_settings()
    tx_settings = load_transformation_settings()

    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(app_settings.database)
    try:
        summary1 = load_from_report_files(engine, tx_settings.outputs.report_json_path)
        summary2 = load_from_report_files(engine, tx_settings.outputs.report_json_path)
        assert summary1.db_hourly_rows_verified == summary2.db_hourly_rows_verified
        assert summary2.energy_kwh_diff < 1e-4
    finally:
        engine.dispose()
