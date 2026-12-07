"""Stage 02 — Data Engineering: Clean Raw Excel -> Processed Parquet & Cleaned Excel."""

from __future__ import annotations

from gridsmart.final_building.config import load_final_building_settings
from gridsmart.final_building.de_pipeline import run_final_de_pipeline

if __name__ == "__main__":
    cfg = load_final_building_settings()
    res = run_final_de_pipeline(cfg)
    print(res)
