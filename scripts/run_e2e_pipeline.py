"""Module 16 reproducible CLI orchestrator for offline training, online replay, and full demo."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from backend.config import load_api_settings
from scripts.run_api_e2e import seed_sqlite_from_parquet
from sqlalchemy import create_engine, event

from gridsmart.config import LoggingConfig, load_settings
from gridsmart.db import create_db_engine
from gridsmart.exceptions import GridSmartError
from gridsmart.logging import configure_logging, get_logger
from gridsmart.pipeline import (
    OfflinePipelineConfig,
    OnlineReplayConfig,
    run_offline_pipeline,
    run_online_workflow,
)


def main(argv: list[str] | None = None) -> int:
    """Execute GridSmart integrated pipeline modes (`demo`, `online`, `offline`)."""
    parser = argparse.ArgumentParser(description="Run GridSmart Module 16 integrated workflows.")
    parser.add_argument(
        "--mode",
        choices=("demo", "online", "offline"),
        default="demo",
        help=(
            "Execution mode: reproducible approved-model demo, online replay, or offline training."
        ),
    )
    parser.add_argument(
        "--forecast-origin",
        type=str,
        default="2014-08-26T00:00:00",
        help="ISO-8601 forecast origin timestamp for `demo` or `online` modes.",
    )
    parser.add_argument(
        "--scenario-level",
        choices=("low", "medium", "high"),
        default="medium",
        help="Flexible load scenario preset for optimization.",
    )
    parser.add_argument(
        "--hard-capacity-kw",
        type=float,
        default=None,
        help="Optional hard grid capacity ceiling in kW.",
    )
    parser.add_argument(
        "--use-env-db",
        action="store_true",
        help="Connect directly to PostgreSQL configured via configs/base.yaml and .env.",
    )
    parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=Path(".tmp/module_16_demo.sqlite"),
        help="Isolated SQLite file used when `--use-env-db` is not set (default demo mode).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("reports/integration"),
        help="Directory for JSON/Markdown execution reports.",
    )
    parser.add_argument(
        "--skip-ingestion",
        action="store_true",
        help="Skip raw archive download/extraction during `offline` mode.",
    )
    args = parser.parse_args(argv)

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=Path("logs/module_16_pipeline.jsonl"),
    )
    logger = get_logger("scripts.run_e2e_pipeline")

    engine = None
    try:
        if args.mode == "offline":
            if args.use_env_db:
                app_cfg = load_settings()
                command.upgrade(Config("alembic.ini"), "head")
                engine = create_db_engine(app_cfg.database)
            off_report = run_offline_pipeline(
                OfflinePipelineConfig(run_ingestion_step=not args.skip_ingestion),
                db_engine=engine,
                output_report_path=args.output_dir / "latest_offline_report.json",
            )
            print(json.dumps(off_report.model_dump(mode="json"), indent=2))
            return 0

        origin_dt = datetime.fromisoformat(args.forecast_origin)
        if args.use_env_db:
            app_cfg = load_settings()
            command.upgrade(Config("alembic.ini"), "head")
            engine = create_db_engine(app_cfg.database)
        else:
            api_cfg = load_api_settings()
            db_url = seed_sqlite_from_parquet(
                db_path=args.sqlite_path,
                parquet_path=Path("data/processed/community_load_hourly.parquet"),
                dataset_id=api_cfg.execution.default_dataset_id,
            )
            engine = create_engine(db_url, connect_args={"check_same_thread": False})

            @event.listens_for(engine, "connect")
            def _sqlite_fk(dbapi_conn, _rec) -> None:  # type: ignore[no-untyped-def]
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.close()

        outputs = run_online_workflow(
            OnlineReplayConfig(
                forecast_origin=origin_dt,
                scenario_level=args.scenario_level,
                hard_capacity_kw=args.hard_capacity_kw,
            ),
            db_engine=engine,
            output_dir=args.output_dir,
        )
        print(outputs.execution_report.model_dump_json(indent=2))
        logger.info(
            "module_16_online_completed",
            extra={
                "execution_id": outputs.execution_report.execution_id,
                "dataset_id": outputs.forecast.dataset_id,
                "model_version": outputs.forecast.model_version,
                "forecast_run_id": outputs.forecast.run_id,
                "optimization_id": outputs.optimization.optimization_id,
                "peak_reduction_kw": outputs.optimization.peak_reduction_kw,
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("module_16_pipeline_failed", extra={"error": str(exc)})
        print(f"Pipeline execution failed: {exc}", file=sys.stderr)
        return 2
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
