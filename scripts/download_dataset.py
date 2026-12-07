"""CLI script to download and extract the raw UCI ElectricityLoadDiagrams20112014 dataset."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig
from gridsmart.exceptions import GridSmartError
from gridsmart.ingestion.config import load_ingestion_settings
from gridsmart.ingestion.downloader import acquire_dataset
from gridsmart.logging import configure_logging, get_logger


def main(argv: list[str] | None = None) -> int:
    """Download, safely extract, checksum, and manifest the raw dataset."""
    parser = argparse.ArgumentParser(
        description="Download and verify the raw UCI ElectricityLoadDiagrams20112014 dataset."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to ingestion YAML configuration (defaults to configs/ingestion.yaml).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-download and re-extraction even if existing checksums verify.",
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
    logger = get_logger("scripts.download_dataset")

    try:
        result = acquire_dataset(settings, force=args.force)
        logger.info(
            "Dataset acquisition completed",
            extra={
                "archive_path": str(result.archive_path),
                "manifest_path": str(result.manifest_path),
                "downloaded": result.downloaded,
                "extracted": result.extracted,
                "archive_sha256": result.manifest.archive.sha256,
            },
        )
        return 0
    except GridSmartError as exc:
        logger.error("Dataset acquisition failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
