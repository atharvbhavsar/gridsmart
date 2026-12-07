"""CLI script for Module 05 hourly community transformation and export."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig
from gridsmart.exceptions import GridSmartError
from gridsmart.logging import configure_logging, get_logger
from gridsmart.processing.transform_config import load_transformation_settings
from gridsmart.processing.transformer import run_transformation_pipeline


def main(argv: list[str] | None = None) -> int:
    """Aggregate cleaned 15-min data to hourly Parquet/CSV and transformation report."""
    parser = argparse.ArgumentParser(
        description="Run Module 05 hourly demand transformation and export."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to transformation YAML config (defaults to configs/transformation.yaml).",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_transformation_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.transform_dataset")

    try:
        result = run_transformation_pipeline(settings)
        logger.info(
            "Hourly transformation succeeded",
            extra={
                "hourly_parquet": str(result.output_paths["hourly_parquet"]),
                "hourly_csv": str(result.output_paths["hourly_csv"]),
                "rows": len(result.hourly_df),
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("Hourly transformation failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
