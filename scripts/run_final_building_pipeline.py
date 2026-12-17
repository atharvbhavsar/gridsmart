"""Run complete pipeline on GridSmart_Final_Raw_Dataset.xlsx: DE -> DB -> ML -> MILP."""

from __future__ import annotations

import json
from pathlib import Path

from gridsmart.final_building.config import load_final_building_settings
from gridsmart.final_building.db_models import (
    create_final_sqlite_engine,
    load_final_processed_to_db,
)
from gridsmart.final_building.de_pipeline import run_final_de_pipeline
from gridsmart.final_building.ml_pipeline import run_final_ml_pipeline
from gridsmart.final_building.service import FinalBuildingService


def main() -> None:
    cfg = load_final_building_settings(Path("configs/final_building.yaml"))
    print("1. Ingesting & cleaning single workbook GridSmart_Final_Raw_Dataset.xlsx...", flush=True)
    de = run_final_de_pipeline(cfg)
    print(
        f"   DE done: {de.cleaned_meter_timestamps:,} cleaned 15m timestamps, "
        f"{de.hourly_flat_rows:,} flat hours, max_diff={de.reconciliation_max_diff_kw:.6f} kW",
        flush=True,
    )

    print("2. Loading final_building database schema...", flush=True)
    db = load_final_processed_to_db(cfg, create_final_sqlite_engine())
    print(f"   DB loaded: {db}", flush=True)

    print("3. Training Building + All-200-Flat ML models...", flush=True)
    ml = run_final_ml_pipeline(cfg)
    print(
        f"   ML done: model={ml.selected_model}, building WAPE={ml.building_test_wape_pct:.2f}%, "
        f"R2={ml.building_test_r2:.4f}, 200-flat WAPE={ml.flat_aggregate_wape_pct:.2f}% "
        f"({ml.evaluated_flat_count} flats evaluated)",
        flush=True,
    )

    print("4. Running pure peak-minimization MILP (Minimize P_max)...", flush=True)
    svc = FinalBuildingService(cfg)
    opt = svc.optimize_building(forecast_date="2026-05-15")
    print(
        json.dumps(
            {
                "de": de.__dict__ | {"quality_report_path": str(de.quality_report_path)},
                "db": db,
                "ml": ml.__dict__ | {"report_path": str(ml.report_path)},
                "milp_2026_05_15": {
                    "status": opt["status"],
                    "is_valid": opt["is_valid"],
                    "original_peak_kw": opt["original_peak_kw"],
                    "optimized_peak_kw": opt["optimized_peak_kw"],
                    "peak_reduction_kw": opt["peak_reduction_kw"],
                    "peak_reduction_pct": opt["peak_reduction_pct"],
                    "energy_conserved": opt["energy_conserved"],
                    "flats_with_schedule_changes": opt["flats_with_schedule_changes"],
                    "appliances_rescheduled": opt["appliances_rescheduled"],
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
