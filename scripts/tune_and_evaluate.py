"""CLI script for Module 08 hyperparameter tuning, freezing, and held-out test evaluation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig
from gridsmart.exceptions import GridSmartError
from gridsmart.forecasting.tuning import run_tuning_and_evaluation_pipeline
from gridsmart.forecasting.tuning_config import load_tuning_settings
from gridsmart.logging import configure_logging, get_logger


def main(argv: list[str] | None = None) -> int:
    """Tune candidates on train/val, freeze winner, and evaluate once on held-out test data."""
    parser = argparse.ArgumentParser(
        description="Run Module 08 hyperparameter tuning and held-out test evaluation."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to tuning YAML config (defaults to configs/tuning.yaml).",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_tuning_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.tune_and_evaluate")

    try:
        result = run_tuning_and_evaluation_pipeline(settings)
        logger.info(
            "Module 08 tuning and test evaluation succeeded",
            extra={
                "selected_trial_id": result.selected_trial_id,
                "model_family": result.selected_model_family,
                "final_model_path": str(result.final_model_path),
                "comparison_report_md": str(result.comparison_report_md_path),
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("Module 08 tuning pipeline failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
