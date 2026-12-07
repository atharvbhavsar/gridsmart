"""CLI script for Module 09 24-hour electricity demand forecasting and historical replay."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from gridsmart.config import LoggingConfig, get_settings
from gridsmart.db import create_db_engine
from gridsmart.exceptions import GridSmartError
from gridsmart.forecasting.db_store import save_forecast_response
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.forecasting.engine_config import load_engine_settings
from gridsmart.logging import configure_logging, get_logger


def main(argv: list[str] | None = None) -> int:
    """Execute a 24-hour community demand forecast or historical replay."""
    parser = argparse.ArgumentParser(
        description="Run Module 09 24-hour demand forecasting engine (historical replay / CLI)."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to engine YAML config (defaults to configs/engine.yaml).",
    )
    parser.add_argument(
        "--origin",
        type=str,
        default=None,
        help="Forecast origin timestamp (e.g., '2014-07-22 00:00:00').",
    )
    parser.add_argument(
        "--latest",
        action="store_true",
        help="Select the final valid 24-hour origin in the historical dataset (historical replay).",
    )
    parser.add_argument(
        "--history-parquet",
        type=Path,
        default=None,
        help="Optional override path to historical hourly demand Parquet.",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional output path to save the 24-hour ForecastResponse JSON.",
    )
    parser.add_argument(
        "--save-db",
        action="store_true",
        help="Persist forecast run and 24 predicted points to PostgreSQL.",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_engine_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.run_forecast")

    try:
        engine = ForecastingEngine.from_settings(settings)
        history_path = args.history_parquet or settings.data.default_hourly_parquet
        if not history_path.exists():
            raise FileNotFoundError(f"Historical demand Parquet not found: {history_path}")

        history_df = pd.read_parquet(history_path)
        ts_col = engine.feature_settings.dataset.timestamp_column
        history_df[ts_col] = pd.to_datetime(history_df[ts_col])

        if args.origin:
            origin_ts = pd.Timestamp(args.origin)
        elif args.latest:
            max_ts = pd.Timestamp(history_df[ts_col].max())
            origin_ts = max_ts.floor("D") - pd.Timedelta(hours=24)
        else:
            max_ts = pd.Timestamp(history_df[ts_col].max())
            origin_ts = max_ts.floor("D")

        response = engine.predict_from_dataframe(
            history_df,
            forecast_origin=origin_ts,
            dataset_id=settings.data.dataset_id,
            execution_mode="historical_replay",
        )

        if args.output_json:
            args.output_json.parent.mkdir(parents=True, exist_ok=True)
            args.output_json.write_text(response.model_dump_json(indent=2), encoding="utf-8")

        if args.save_db:
            db_cfg = get_settings().database
            db_engine = create_db_engine(db_cfg)
            try:
                save_forecast_response(db_engine, response)
            finally:
                db_engine.dispose()

        print(response.model_dump_json(indent=2))
        logger.info(
            "cli_forecast_completed",
            extra={
                "run_id": response.run_id,
                "model_version": response.model_version,
                "forecast_origin": response.forecast_origin.isoformat(),
                "summary_total_kwh": round(response.summary_total_kwh, 3),
                "saved_to_db": args.save_db,
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("CLI forecast failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
