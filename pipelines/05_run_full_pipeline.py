"""Stage 05 — Run Complete End-to-End Data Science Pipeline (Stages 01 -> 04)."""

from __future__ import annotations

from gridsmart.final_building.config import load_final_building_settings
from gridsmart.final_building.de_pipeline import run_final_de_pipeline
from gridsmart.final_building.excel_builder import build_final_raw_excel_dataset
from gridsmart.final_building.ml_pipeline import run_final_ml_pipeline
from gridsmart.final_building.service import FinalBuildingService

if __name__ == "__main__":
    cfg = load_final_building_settings()
    print("[01] Raw Excel:", build_final_raw_excel_dataset(cfg))
    print("[02] Data Engineering:", run_final_de_pipeline(cfg))
    print("[03] ML Training & Eval:", run_final_ml_pipeline(cfg))
    svc = FinalBuildingService(cfg)
    opt = svc.optimize_building(forecast_date="2026-05-15", flexibility_level="default")
    print(
        "[04] MILP Optimization:",
        opt["original_peak_kw"],
        "->",
        opt["optimized_peak_kw"],
        f"({opt['peak_reduction_pct']}%)",
    )
