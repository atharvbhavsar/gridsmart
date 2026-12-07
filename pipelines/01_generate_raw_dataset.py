"""Stage 01 — Generate Combined Raw Noisy Excel Dataset (GreenView Residency)."""

from __future__ import annotations

from gridsmart.final_building.config import load_final_building_settings
from gridsmart.final_building.excel_builder import build_final_raw_excel_dataset

if __name__ == "__main__":
    cfg = load_final_building_settings()
    res = build_final_raw_excel_dataset(cfg)
    print(res)
