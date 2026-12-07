"""Stage 03 — ML Training & Chronological Recursive 24h Evaluation."""

from __future__ import annotations

from gridsmart.final_building.config import load_final_building_settings
from gridsmart.final_building.ml_pipeline import run_final_ml_pipeline

if __name__ == "__main__":
    cfg = load_final_building_settings()
    res = run_final_ml_pipeline(cfg)
    print(res)
