"""CLI script for Module 11 simulated flexible-load scenario generation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from gridsmart.config import LoggingConfig, get_settings
from gridsmart.db import create_db_engine
from gridsmart.exceptions import GridSmartError
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.forecasting.schemas import ForecastResponse
from gridsmart.logging import configure_logging, get_logger
from gridsmart.optimization.device_config import load_device_settings
from gridsmart.optimization.device_schemas import ScenarioLevel
from gridsmart.optimization.device_simulator import generate_simulated_devices
from gridsmart.optimization.scenario_store import save_flexible_scenario


def _render_scenario_summary_md(summaries: list[dict[str, object]]) -> str:
    lines = [
        "# Module 11 — Simulated Flexible-Load Scenarios Summary",
        "",
        "> [!NOTE]",
        "> All devices and load profiles below are simulated flexible community assets stacked",
        "> on background demand (`original = background + simulated_flexible`); they do NOT",
        "> represent measured physical appliances. Constant rated power per hour is assumed in v1.",
        "",
        "| Scenario | Seed | Devices | Enabled | Background (kWh) | Flexible (kWh) | "
        "Original Total (kWh) | Background Peak (kW) | Original Peak (kW) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in summaries:
        lines.append(
            f"| `{s['scenario_level']}` | {s['random_seed']} | {s['device_count']} | "
            f"{s['enabled_device_count']} | {s['background_total_kwh']:,.2f} | "
            f"{s['flexible_total_kwh']:,.2f} | {s['original_total_kwh']:,.2f} | "
            f"{s['background_peak_kw']:,.2f} | {s['original_peak_kw']:,.2f} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Generate reproducible low, medium, and high flexible-load scenarios."""
    parser = argparse.ArgumentParser(
        description="Run Module 11 flexible-load simulator for low/medium/high scenarios."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to devices YAML config (defaults to configs/devices.yaml).",
    )
    parser.add_argument(
        "--forecast-json",
        type=Path,
        default=None,
        help="Path to saved ForecastResponse JSON (recommended).",
    )
    parser.add_argument(
        "--origin",
        type=str,
        default=None,
        help="Optional forecast origin to run Module 09 historical replay if JSON not given.",
    )
    parser.add_argument(
        "--levels",
        nargs="+",
        default=["low", "medium", "high"],
        choices=["low", "medium", "high"],
        help="Scenario flexibility tiers to generate.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional random seed override.",
    )
    parser.add_argument(
        "--save-db",
        action="store_true",
        help="Persist generated scenarios and device rosters into PostgreSQL.",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_device_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.generate_device_scenarios")

    try:
        if args.forecast_json is not None:
            if not args.forecast_json.exists():
                raise FileNotFoundError(f"Forecast JSON not found: {args.forecast_json}")
            forecast = ForecastResponse.model_validate_json(
                args.forecast_json.read_text(encoding="utf-8")
            )
        elif args.origin is not None:
            eng = ForecastingEngine.from_config()
            hist_path = eng.settings.data.default_hourly_parquet
            if not hist_path.exists():
                raise FileNotFoundError(f"Historical Parquet not found: {hist_path}")
            hist_df = pd.read_parquet(hist_path)
            forecast = eng.predict_from_dataframe(
                hist_df, forecast_origin=args.origin, execution_mode="historical_replay"
            )
        else:
            raise ValueError("Specify either --forecast-json or --origin")

        out_dir = settings.outputs.scenarios_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        origin_tag = forecast.forecast_origin.strftime("%Y_%m_%d")
        summary_rows: list[dict[str, object]] = []
        profile_rows: list[dict[str, object]] = []

        db_engine = create_db_engine(get_settings().database) if args.save_db else None
        try:
            for lvl_str in args.levels:
                lvl: ScenarioLevel = lvl_str  # type: ignore[assignment]
                scenario = generate_simulated_devices(
                    forecast, settings, scenario_level=lvl, seed_override=args.seed
                )
                out_json = out_dir / f"scenario_{lvl}_{origin_tag}.json"
                out_json.write_text(scenario.model_dump_json(indent=2), encoding="utf-8")

                for prof in scenario.device_profiles:
                    for h, val in enumerate(prof.hourly_kw):
                        profile_rows.append(
                            {
                                "scenario_level": lvl,
                                "scenario_id": scenario.scenario_id,
                                "device_id": prof.device_id,
                                "device_type": prof.device_type,
                                "enabled": prof.enabled,
                                "horizon_step": h + 1,
                                "timestamp_start": scenario.timestamps[h].isoformat(),
                                "demand_kw": val,
                            }
                        )

                summary_rows.append(
                    {
                        "scenario_level": lvl,
                        "scenario_id": scenario.scenario_id,
                        "random_seed": scenario.random_seed,
                        "device_count": scenario.device_count,
                        "enabled_device_count": scenario.enabled_device_count,
                        "background_total_kwh": scenario.background_total_kwh,
                        "flexible_total_kwh": scenario.flexible_total_kwh,
                        "original_total_kwh": scenario.original_total_kwh,
                        "background_peak_kw": scenario.background_peak_kw,
                        "original_peak_kw": scenario.original_peak_kw,
                    }
                )
                if db_engine is not None:
                    save_flexible_scenario(db_engine, scenario)
        finally:
            if db_engine is not None:
                db_engine.dispose()

        pd.DataFrame.from_records(profile_rows).to_csv(
            out_dir / f"device_profiles_{origin_tag}.csv", index=False
        )
        summary_md = out_dir / f"scenario_summary_{origin_tag}.md"
        summary_md.write_text(_render_scenario_summary_md(summary_rows), encoding="utf-8")

        logger.info(
            "scenarios_generated",
            extra={
                "levels": args.levels,
                "origin": forecast.forecast_origin.isoformat(),
                "summary_md": str(summary_md),
                "saved_to_db": args.save_db,
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("Scenario generation failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
