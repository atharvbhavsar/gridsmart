"""End-to-end runner for GreenView Residency DE, DB load, ML training, and MILP check."""

from __future__ import annotations

import json
from pathlib import Path

from gridsmart.society.config import load_demo_society_settings
from gridsmart.society.db_models import create_demo_sqlite_engine, load_society_processed_to_db
from gridsmart.society.de_pipeline import run_society_de_pipeline
from gridsmart.society.ml_pipeline import run_society_ml_pipeline
from gridsmart.society.service import SocietyService


def main() -> None:
    cfg = load_demo_society_settings(Path("configs/demo_society.yaml"))
    print("1. Running Data Engineering pipeline from raw Excel...", flush=True)
    de_res = run_society_de_pipeline(cfg)
    print(
        f"   DE done: {de_res.cleaned_meter_rows:,} cleaned rows, "
        f"max_diff={de_res.reconciliation_max_diff_kw:.6f} kW",
        flush=True,
    )

    print("2. Loading cleaned tables into SQLite demo schema...", flush=True)
    db_counts = load_society_processed_to_db(cfg, create_demo_sqlite_engine())
    print(f"   DB loaded: {db_counts}", flush=True)

    print("3. Training & evaluating Society / Building / Flat ML models...", flush=True)
    ml_res = run_society_ml_pipeline(cfg)
    print(
        f"   ML done: model={ml_res.selected_model}, "
        f"test WAPE={ml_res.test_wape_pct:.2f}%, R2={ml_res.test_r2:.4f}",
        flush=True,
    )

    print("4. Running coordinated 200-flat MILP + ToU cost optimization...", flush=True)
    svc = SocietyService(cfg)
    opt_res = svc.optimize_society(forecast_date="2026-05-15", mode="balanced")
    summary = {
        "de": {
            "raw_meter_rows": de_res.raw_meter_rows,
            "cleaned_meter_rows": de_res.cleaned_meter_rows,
            "rejected_meter_rows": de_res.rejected_meter_rows,
            "hourly_society_rows": de_res.hourly_society_rows,
            "reconciliation_max_diff_kw": round(de_res.reconciliation_max_diff_kw, 6),
        },
        "db_counts": db_counts,
        "ml": {
            "selected_model": ml_res.selected_model,
            "test_wape_pct": round(ml_res.test_wape_pct, 4),
            "test_rmse_kw": round(ml_res.test_rmse_kw, 2),
            "test_r2": round(ml_res.test_r2, 4),
            "building_wape_pct": {k: round(v, 3) for k, v in ml_res.building_wape_pct.items()},
            "flat_shared_wape_pct": round(ml_res.flat_shared_wape_pct, 3),
        },
        "milp_demo_2026_05_15": {
            "status": opt_res["status"],
            "is_valid": opt_res["is_valid"],
            "original_peak_kw": opt_res["original_peak_kw"],
            "optimized_peak_kw": opt_res["optimized_peak_kw"],
            "peak_reduction_pct": opt_res["peak_reduction_pct"],
            "original_cost_inr": opt_res["original_cost_inr"],
            "optimized_cost_inr": opt_res["optimized_cost_inr"],
            "cost_savings_inr": opt_res["cost_savings_inr"],
            "rescheduled_devices": opt_res["rescheduled_devices"],
            "participating_flats": opt_res["participating_flats"],
        },
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
