"""Stage 04 — MILP Peak Demand Optimization (Minimize P_max)."""

from __future__ import annotations

from gridsmart.final_building.service import FinalBuildingService

if __name__ == "__main__":
    svc = FinalBuildingService()
    out = svc.optimize_building(forecast_date="2026-05-15", flexibility_level="default")
    print(
        {
            "status": out["status"],
            "original_peak_kw": out["original_peak_kw"],
            "optimized_peak_kw": out["optimized_peak_kw"],
            "peak_reduction_pct": out["peak_reduction_pct"],
            "appliances_rescheduled": out["appliances_rescheduled"],
        }
    )
