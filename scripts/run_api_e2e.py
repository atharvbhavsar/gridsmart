"""Launch the real GridSmart FastAPI backend seeded from processed hourly parquet into SQLite.

Used by Playwright end-to-end integration tests when a standalone Docker PostgreSQL
instance is offline, while exercising the real FastAPI routers, GridSmartRepository,
ForecastingEngine (trained XGBoost artifact), PeakAnalyzer, PuLP/HiGHS MILP solver,
and empirical report artifacts.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import uvicorn
from backend.app import create_app
from backend.config import load_api_settings
from sqlalchemy import create_engine, event

from gridsmart.db_models import SCHEMA_NAME, Base, DatasetRecord, HourlyEnergyReading


def seed_sqlite_from_parquet(db_path: Path, parquet_path: Path, dataset_id: str) -> str:
    """Populate an isolated SQLite database with processed hourly community demand."""
    if db_path.exists():
        db_path.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    db_url = f"sqlite:///{db_path.resolve().as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _rec) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

    mapped_engine = engine.execution_options(schema_translate_map={SCHEMA_NAME: None})
    Base.metadata.create_all(mapped_engine)

    df = pd.read_parquet(parquet_path)
    df["timestamp_start"] = pd.to_datetime(df["timestamp_start"])
    df_load = df.copy()
    now_utc = datetime.now(UTC)

    with mapped_engine.begin() as conn:
        conn.execute(
            DatasetRecord.__table__.insert(),
            {
                "dataset_id": dataset_id,
                "dataset_name": (
                    "UCI Community Load (2012-2014 Real + 2015-May 2026 Synthetic-Extended)"
                ),
                "source_name": "UCI ELD 2011-2014 + Synthetic Extension (2015-May 2026)",
                "source_url": "https://archive.ics.uci.edu/dataset/321",
                "timezone": "Europe/Lisbon",
                "timestamp_convention": "hour_start_left_closed_left",
                "power_unit": "kW",
                "energy_unit": "kWh",
                "resolution_minutes": 60,
                "customer_count": int(df_load["customer_count"].iloc[0]),
                "customer_population_hash": "e2e_verified_population_hash",
                "start_timestamp": df_load["timestamp_start"].min().to_pydatetime(),
                "end_timestamp": df_load["timestamp_start"].max().to_pydatetime(),
                "row_count": int(len(df_load)),
                "is_simulated_community": True,
                "processed_file_sha256": "e2e_parquet_sha256",
                "created_at_utc": now_utc,
                "updated_at_utc": now_utc,
            },
        )

        records = []
        for row in df_load.itertuples(index=False):
            records.append(
                {
                    "dataset_id": dataset_id,
                    "timestamp_start": row.timestamp_start.to_pydatetime(),
                    "avg_power_kw": float(row.avg_power_kw),
                    "energy_kwh": float(row.energy_kwh),
                    "peak_15min_kw": float(row.peak_15min_kw),
                    "min_15min_kw": float(row.min_15min_kw),
                    "customer_count": int(row.customer_count),
                    "observed_intervals": int(row.observed_intervals),
                    "expected_intervals": int(row.expected_intervals),
                    "completeness_ratio": float(row.completeness_ratio),
                    "is_complete_hour": bool(row.is_complete_hour),
                    "imputed_interval_count": int(row.imputed_interval_count),
                    "imputed_cell_count": int(row.imputed_cell_count),
                    "dst_adjusted_intervals": int(row.dst_adjusted_intervals),
                    "suspicious_spike_count": int(row.suspicious_spike_count),
                    "is_simulated_aggregate": bool(row.is_simulated_aggregate),
                }
            )

        chunk_size = 1000
        for idx in range(0, len(records), chunk_size):
            conn.execute(HourlyEnergyReading.__table__.insert(), records[idx : idx + chunk_size])

    engine.dispose()
    return db_url


def main(argv: list[str] | None = None) -> int:
    """Seed SQLite and launch FastAPI server."""
    parser = argparse.ArgumentParser(description="Start GridSmart E2E FastAPI server.")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db-path", type=Path, default=Path(".tmp/e2e_gridsmart.sqlite"))
    parser.add_argument(
        "--parquet-path",
        type=Path,
        default=Path("data/processed/community_load_hourly.parquet"),
    )
    args = parser.parse_args(argv)

    cfg = load_api_settings()
    db_url = seed_sqlite_from_parquet(
        db_path=args.db_path,
        parquet_path=args.parquet_path,
        dataset_id=cfg.execution.default_dataset_id,
    )
    engine = create_engine(db_url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _rec) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

    app = create_app(api_settings=cfg, engine=engine)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
