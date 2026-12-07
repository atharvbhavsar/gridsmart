"""CLI script to run idempotent raw dataset acquisition and streaming validation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig
from gridsmart.exceptions import GridSmartError
from gridsmart.ingestion.config import load_ingestion_settings
from gridsmart.ingestion.pipeline import run_ingestion
from gridsmart.logging import configure_logging, get_logger


def main(argv: list[str] | None = None) -> int:
    """Execute Module 02 ingestion pipeline and print reconciled raw statistics."""
    parser = argparse.ArgumentParser(
        description=(
            "Acquire, verify, and parse the raw UCI ElectricityLoadDiagrams20112014 dataset."
        )
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to ingestion YAML configuration (defaults to configs/ingestion.yaml).",
    )
    parser.add_argument(
        "--force-download",
        action="store_true",
        help="Force re-download and re-extraction of the archive.",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_ingestion_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.paths.log_file,
    )
    logger = get_logger("scripts.ingest_dataset")

    try:
        result = run_ingestion(settings, force_download=args.force_download)
        report = result.parse_report
        logger.info(
            "Raw ingestion pipeline succeeded",
            extra={
                "raw_file": str(result.raw_file_path),
                "row_count": report.row_count,
                "total_record_count": report.total_record_count,
                "column_count": report.column_count,
                "customer_count": len(report.customer_ids),
                "malformed_record_count": report.malformed_record_count,
                "downloaded": result.acquisition.downloaded,
                "extracted": result.acquisition.extracted,
            },
        )
        return 0
    except GridSmartError as exc:
        logger.error("Raw ingestion pipeline failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
