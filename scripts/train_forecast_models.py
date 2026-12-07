"""CLI script for Module 07 forecasting model training and walk-forward validation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig
from gridsmart.exceptions import GridSmartError
from gridsmart.forecasting.config import load_forecasting_settings
from gridsmart.forecasting.pipeline import run_forecasting_pipeline
from gridsmart.logging import configure_logging, get_logger


def main(argv: list[str] | None = None) -> int:
    """Train all 5 forecasting models and run zero-leakage 24h walk-forward evaluation."""
    parser = argparse.ArgumentParser(
        description="Train Module 07 forecasting models and run 24h walk-forward validation."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to forecasting YAML config (defaults to configs/forecasting.yaml).",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_forecasting_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.train_forecast_models")

    try:
        result = run_forecasting_pipeline(settings)
        logger.info(
            "Forecasting pipeline succeeded",
            extra={
                "best_model_name": result.best_model_name,
                "primary_metric": result.primary_selection_metric,
                "comparison_csv": str(result.comparison_csv_path),
                "report_md": str(result.evaluation_report_md_path),
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("Forecasting pipeline failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
