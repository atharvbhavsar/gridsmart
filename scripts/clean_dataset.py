"""Reusable CLI script for Module 04 data cleaning and quality validation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig
from gridsmart.exceptions import GridSmartError
from gridsmart.logging import configure_logging, get_logger
from gridsmart.processing.config import load_cleaning_settings
from gridsmart.processing.pipeline import execute_cleaning_and_validation


def main(argv: list[str] | None = None) -> int:
    """Run Module 04 cleaning, validation, and before-after reporting."""
    parser = argparse.ArgumentParser(
        description="Run Module 04 causal data cleaning and quality validation."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to cleaning YAML config (defaults to configs/cleaning.yaml).",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_cleaning_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.clean_dataset")

    try:
        result = execute_cleaning_and_validation(settings)
        rec = result.artifacts.reconciliation
        logger.info(
            "Cleaning pipeline succeeded",
            extra={
                "cleaned_path": str(result.output_paths["cleaned_path"]),
                "rejected_path": str(result.output_paths["rejected_path"]),
                "quality_report_path": str(result.output_paths["quality_report_path"]),
                "accepted_rows": rec.final_accepted_rows,
                "corrected_cells": rec.corrected_cells_count,
                "flagged_spikes": rec.flagged_spike_cells_count,
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("Cleaning pipeline failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
