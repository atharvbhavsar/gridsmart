"""Verify GridSmart configuration, structured logging, and PostgreSQL connectivity."""

from __future__ import annotations

import argparse
import sys

from gridsmart.config import load_settings
from gridsmart.db import check_database_connection
from gridsmart.exceptions import GridSmartError
from gridsmart.logging import configure_logging, get_logger


def main(argv: list[str] | None = None) -> int:
    """Run startup verification checks and return an exit code."""
    parser = argparse.ArgumentParser(description="Verify GridSmart environment setup.")
    parser.add_argument(
        "--skip-db",
        action="store_true",
        help="Skip PostgreSQL connectivity check.",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_settings()
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(settings.logging)
    logger = get_logger("scripts.check_env")
    logger.info(
        "Configuration loaded",
        extra={
            "environment": settings.app.environment,
            "forecast_horizon_hours": settings.domain.forecast_horizon_hours,
            "resolution_minutes": settings.domain.resolution_minutes,
        },
    )

    if not args.skip_db:
        try:
            version_str = check_database_connection(settings.database)
            logger.info("PostgreSQL check passed", extra={"server_version": version_str})
        except GridSmartError as exc:
            logger.error("PostgreSQL check failed", extra={"error": str(exc)})
            return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
