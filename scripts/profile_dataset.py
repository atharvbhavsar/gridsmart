"""Reusable CLI script for Module 03 data profiling and EDA generation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig
from gridsmart.exceptions import GridSmartError
from gridsmart.logging import configure_logging, get_logger
from gridsmart.profiling.config import load_profiling_settings
from gridsmart.profiling.pipeline import run_profiling_pipeline


def main(argv: list[str] | None = None) -> int:
    """Run read-only profiling and EDA generation on the raw dataset."""
    parser = argparse.ArgumentParser(
        description="Run Module 03 data profiling and EDA on raw electricity load data."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to profiling YAML config (defaults to configs/profiling.yaml).",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_profiling_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.profile_dataset")

    try:
        result = run_profiling_pipeline(settings)
        logger.info(
            "Profiling completed successfully",
            extra={
                "quality_report": str(result.quality_report_path),
                "customer_profile": str(result.customer_profile_path),
                "customer_selection": str(result.customer_selection_path),
                "cleaning_rules": str(result.cleaning_rules_path),
                "figures_generated": len(result.figure_paths),
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("Profiling failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
