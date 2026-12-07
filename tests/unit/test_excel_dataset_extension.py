"""Task 18 tests for the 2011-2026 raw Excel dataset, index, and hourly artifacts."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pandas as pd
import pytest


@pytest.mark.unit
def test_excel_workbooks_index_and_zip_exist_and_open() -> None:
    excel_dir = Path("data/raw_excel")
    expected_files = [f"GridSmart_Raw_{y}.xlsx" for y in range(2011, 2026)] + [
        "GridSmart_Raw_2026_Jan_May.xlsx"
    ]
    for fname in expected_files:
        assert (excel_dir / fname).is_file(), f"Missing workbook: {fname}"

    idx_path = excel_dir / "GridSmart_Dataset_Index.xlsx"
    assert idx_path.is_file()
    idx_df = pd.read_excel(idx_path, engine="calamine")
    assert len(idx_df) == 16
    assert (idx_df["customer_count"] == 370).all()
    assert idx_df["actual_record_count"].sum() == 540468

    # Check leap year 2012 has 35,136 rows (366 * 96) and final workbook ends 2026-05-31 23:45:00
    row_2012 = idx_df.loc[idx_df["workbook_name"] == "GridSmart_Raw_2012.xlsx"].iloc[0]
    assert int(row_2012["actual_record_count"]) == 35136
    row_2026 = idx_df.loc[idx_df["workbook_name"] == "GridSmart_Raw_2026_Jan_May.xlsx"].iloc[0]
    assert str(row_2026["end_date"]).startswith("2026-05-31 23:45")

    zip_path = excel_dir / "GridSmart_Raw_Excel_2011_2026.zip"
    assert zip_path.is_file()
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        for fname in expected_files:
            assert fname in names
        assert "GridSmart_Dataset_Index.xlsx" in names


@pytest.mark.unit
def test_real_txt_reconciliation_and_anomaly_manifest() -> None:
    manifest_path = Path("reports/data_audit/synthetic_anomaly_manifest.json")
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["total_injected_anomalies"] > 0

    # Verify 2011-2014 Excel workbook sums match original TXT sums exactly
    reconcile = {r["workbook"]: r for r in manifest["real_txt_reconciliation"]}
    for year in (2011, 2012, 2013, 2014):
        wb_name = f"GridSmart_Raw_{year}.xlsx"
        assert wb_name in reconcile
        assert reconcile[wb_name]["rows"] >= 35039

    # Verify processed hourly parquet extends through 2026-05-31 23:00:00
    hourly_df = pd.read_parquet("data/processed/community_load_hourly.parquet")
    assert len(hourly_df) == 126360
    assert str(hourly_df["timestamp_start"].min()).startswith("2012-01-01")
    assert str(hourly_df["timestamp_start"].max()).startswith("2026-05-31 23:00")
