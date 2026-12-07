"""CLI script to load processed hourly community data idempotently into PostgreSQL."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.exc import SQLAlchemyError

from gridsmart.config import load_settings
from gridsmart.db import create_db_engine
from gridsmart.exceptions import DatabaseConnectionError, GridSmartError
from gridsmart.logging import configure_logging, get_logger
from gridsmart.processing.db_loader import load_from_report_files
from gridsmart.processing.transform_config import load_transformation_settings


def main(argv: list[str] | None = None) -> int:
    """Run Alembic migrations and load transformed hourly data into PostgreSQL."""
    parser = argparse.ArgumentParser(
        description="Apply Alembic migrations and load processed hourly data into PostgreSQL."
    )
    parser.add_argument(
        "--transform-config",
        type=Path,
        default=None,
        help="Path to transformation YAML config (defaults to configs/transformation.yaml).",
    )
    parser.add_argument(
        "--skip-migrations",
        action="store_true",
        help="Skip running `alembic upgrade head` before loading.",
    )
    args = parser.parse_args(argv)

    try:
        app_settings = load_settings()
        tx_settings = load_transformation_settings(args.transform_config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(app_settings.logging, log_file=Path("logs/db_load.jsonl"))
    logger = get_logger("scripts.load_to_postgres")

    try:
        if not args.skip_migrations:
            alembic_cfg = Config("alembic.ini")
            try:
                command.upgrade(alembic_cfg, "head")
            except SQLAlchemyError as exc:
                raise DatabaseConnectionError(f"Failed to apply Alembic migrations: {exc}") from exc
            logger.info("Alembic migrations applied up to head")

        engine = create_db_engine(app_settings.database)
        try:
            summary = load_from_report_files(engine, tx_settings.outputs.report_json_path)
        finally:
            engine.dispose()

        logger.info(
            "PostgreSQL loading and verification completed",
            extra={
                "dataset_id": summary.dataset_id,
                "hourly_rows_verified": summary.db_hourly_rows_verified,
                "customers_verified": summary.db_customers_verified,
                "energy_kwh_diff": summary.energy_kwh_diff,
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("PostgreSQL load failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
