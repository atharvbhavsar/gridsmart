"""CLI script for Module 06 causal feature engineering and chronological splitting."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig
from gridsmart.exceptions import GridSmartError
from gridsmart.features.config import load_feature_settings
from gridsmart.features.pipeline import run_feature_pipeline
from gridsmart.logging import configure_logging, get_logger


def main(argv: list[str] | None = None) -> int:
    """Build causal features and export train/validation/test datasets and schema."""
    parser = argparse.ArgumentParser(
        description="Run Module 06 feature engineering and chronological 70/15/15 split."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to features YAML config (defaults to configs/features.yaml).",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_feature_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.build_features")

    try:
        result = run_feature_pipeline(settings)
        logger.info(
            "Feature engineering succeeded",
            extra={
                "train_rows": len(result.train_df),
                "validation_rows": len(result.validation_df),
                "test_rows": len(result.test_df),
                "feature_count": len(result.schema.feature_names),
                "schema_path": str(result.output_paths["feature_schema"]),
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("Feature engineering failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
