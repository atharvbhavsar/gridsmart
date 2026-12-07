"""CLI script for Module 10 peak demand detection and demand-risk analysis."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig, get_settings
from gridsmart.db import create_db_engine
from gridsmart.exceptions import GridSmartError
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.forecasting.schemas import ForecastResponse
from gridsmart.logging import configure_logging, get_logger
from gridsmart.optimization.peak_config import load_peak_risk_settings
from gridsmart.optimization.peak_detection import analyze_forecast_peaks
from gridsmart.optimization.peak_store import save_peak_analysis


def main(argv: list[str] | None = None) -> int:
    """Detect peaks, capacity utilization, and risk periods on a 24h forecast output."""
    parser = argparse.ArgumentParser(
        description="Run Module 10 peak demand detection and demand-risk analysis."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to peak risk YAML config (defaults to configs/peak_risk.yaml).",
    )
    parser.add_argument(
        "--forecast-json",
        type=Path,
        default=None,
        help="Path to saved ForecastResponse JSON from Module 09.",
    )
    parser.add_argument(
        "--origin",
        type=str,
        default=None,
        help="Optional forecast origin to run historical replay via Module 09 engine first.",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Output path to save PeakAnalysisResult JSON.",
    )
    parser.add_argument(
        "--save-db",
        action="store_true",
        help="Persist PeakAnalysisResult into PostgreSQL (requires parent forecast run in DB).",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_peak_risk_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.detect_peaks")

    try:
        if args.forecast_json is not None:
            if not args.forecast_json.exists():
                raise FileNotFoundError(f"Forecast JSON not found: {args.forecast_json}")
            forecast = ForecastResponse.model_validate_json(
                args.forecast_json.read_text(encoding="utf-8")
            )
        elif args.origin is not None:
            import pandas as pd

            eng = ForecastingEngine.from_config()
            hist_path = eng.settings.data.default_hourly_parquet
            if not hist_path.exists():
                raise FileNotFoundError(f"Historical hourly Parquet not found: {hist_path}")
            hist_df = pd.read_parquet(hist_path)
            forecast = eng.predict_from_dataframe(
                hist_df,
                forecast_origin=args.origin,
                execution_mode="historical_replay",
            )
        else:
            raise ValueError("Specify either --forecast-json or --origin")

        result = analyze_forecast_peaks(forecast, settings)
        out_path = args.output_json or (
            settings.outputs.report_dir
            / f"peak_analysis_{forecast.forecast_origin.strftime('%Y_%m_%d')}.json"
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")

        if args.save_db:
            db_engine = create_db_engine(get_settings().database)
            try:
                save_peak_analysis(db_engine, result)
            finally:
                db_engine.dispose()

        print(result.model_dump_json(indent=2))
        logger.info(
            "peak_analysis_completed",
            extra={
                "analysis_id": result.analysis_id,
                "run_id": result.run_id,
                "peak_kw": round(result.peak_kw, 3),
                "load_factor": round(result.load_factor, 4) if result.load_factor else None,
                "overall_risk_level": result.overall_risk_level,
                "peak_period_count": len(result.peak_periods),
                "exceedance_hour_count": result.exceedance_hour_count,
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("Peak detection failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
