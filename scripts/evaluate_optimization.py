"""CLI script for Module 13 forecast-aware vs realized optimization evaluation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig
from gridsmart.exceptions import GridSmartError
from gridsmart.logging import configure_logging, get_logger
from gridsmart.optimization.eval_config import load_evaluation_settings
from gridsmart.optimization.evaluation import run_optimization_evaluation


def main(argv: list[str] | None = None) -> int:
    """Run controlled held-out optimization evaluation comparing Original, Greedy, and MILP."""
    parser = argparse.ArgumentParser(
        description="Run Module 13 optimization evaluation (forecast-aware vs realized)."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to evaluation YAML config (defaults to configs/evaluation.yaml).",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_evaluation_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.evaluate_optimization")

    try:
        res = run_optimization_evaluation(settings)
        logger.info(
            "optimization_evaluation_cli_succeeded",
            extra={
                "rows": int(len(res.results_df)),
                "report_md": str(res.report_md_path),
                "figures": len(res.figure_paths),
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("Optimization evaluation CLI failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
