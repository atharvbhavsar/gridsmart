"""CLI script to generate the complete 200-flat GreenView Residency raw Excel datasets."""

from __future__ import annotations

import json
from pathlib import Path

from gridsmart.society.config import load_demo_society_settings
from gridsmart.society.master_generator import export_master_workbooks, generate_master_datasets
from gridsmart.society.readings_generator import generate_and_export_society_timeseries


def main() -> None:
    cfg = load_demo_society_settings(Path("configs/demo_society.yaml"))
    cfg.paths.ensure_all_dirs()
    bundle = generate_master_datasets(cfg)
    master_paths = export_master_workbooks(bundle, cfg)
    res = generate_and_export_society_timeseries(bundle, cfg)

    summary = {
        "society_name": cfg.society.society_name,
        "buildings": len(bundle.buildings_df),
        "flats": len(bundle.flats_df),
        "residents": len(bundle.residents_df),
        "meters": len(bundle.meters_df),
        "appliances": len(bundle.appliances_df),
        "master_workbooks": len(master_paths),
        "monthly_reading_workbooks": len(res.monthly_reading_workbooks),
        "monthly_schedule_workbooks": len(res.monthly_schedule_workbooks),
        "total_raw_meter_rows": res.total_raw_meter_rows,
        "total_device_operations": res.total_device_operations,
        "total_injected_defect_batches": res.total_injected_defects,
        "index_path": str(res.index_path),
        "zip_path": str(res.zip_path),
        "zip_size_mb": round(res.zip_path.stat().st_size / (1024 * 1024), 2),
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
