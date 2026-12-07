"""Build single combined raw Excel workbook GridSmart_Final_Raw_Dataset.xlsx."""

from __future__ import annotations

import json
from pathlib import Path

from gridsmart.final_building.config import load_final_building_settings
from gridsmart.final_building.excel_builder import build_final_raw_excel_dataset


def main() -> None:
    cfg = load_final_building_settings(Path("configs/final_building.yaml"))
    res = build_final_raw_excel_dataset(cfg)
    print(
        json.dumps(
            {
                "workbook_path": str(res.workbook_path),
                "file_size_mb": round(res.file_size_bytes / (1024 * 1024), 2),
                "sha256": res.sha256_checksum,
                "worksheets": res.worksheet_names,
                "flat_count": res.flat_count,
                "appliance_count": res.appliance_count,
                "meter_row_count": res.meter_row_count,
                "appliance_session_count": res.appliance_session_count,
                "request_count": res.request_count,
                "defect_count": res.defect_count,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
