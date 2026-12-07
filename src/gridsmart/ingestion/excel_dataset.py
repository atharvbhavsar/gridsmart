"""Convert 2011-2014 UCI TXT to raw Excel and generate realistic 2015-2026 synthetic Excel."""

from __future__ import annotations

import hashlib
import json
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xlsxwriter


@dataclass(frozen=True)
class WorkbookMetadata:
    workbook_name: str
    start_date: str
    end_date: str
    actual_record_count: int
    customer_count: int
    data_frequency: str
    data_source: str
    file_size_bytes: int
    sha256_checksum: str


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_xlsx_streaming(
    out_path: Path,
    columns: list[str],
    timestamps: list[Any],
    matrix: np.ndarray,
    data_sources: list[str],
    override_cells: dict[tuple[int, int], Any] | None = None,
) -> None:
    """Write a wide raw Excel workbook using xlsxwriter constant_memory streaming."""
    wb = xlsxwriter.Workbook(str(out_path), {"constant_memory": True, "nan_inf_to_errors": True})
    ws = wb.add_worksheet("RawLoadData")
    ws.write_row(0, 0, columns)

    n_rows, n_cust = matrix.shape
    overrides = override_cells or {}

    # Pre-group cell overrides by row index for O(1) lookup during streaming
    row_overrides: dict[int, dict[int, Any]] = {}
    for (r_idx, c_idx), val in overrides.items():
        row_overrides.setdefault(r_idx, {})[c_idx] = val

    for r_idx in range(n_rows):
        row_vals = matrix[r_idx].tolist()
        if r_idx in row_overrides:
            for c_idx, ov in row_overrides[r_idx].items():
                row_vals[c_idx] = ov
        # Replace NaN with None (blank cell in Excel)
        cleaned_vals = [None if (isinstance(v, float) and np.isnan(v)) else v for v in row_vals]
        ws.write_row(r_idx + 1, 0, [timestamps[r_idx], *cleaned_vals, data_sources[r_idx]])

    wb.close()


def _season_index(month: int) -> int:
    if month in (12, 1, 2):
        return 0
    if month in (3, 4, 5):
        return 1
    if month in (6, 7, 8):
        return 2
    return 3


def build_extended_raw_excel_dataset(
    txt_path: Path = Path("data/raw/LD2011_2014.txt"),
    excel_dir: Path = Path("data/raw_excel"),
    audit_dir: Path = Path("reports/data_audit"),
    seed: int = 20260531,
) -> dict[str, Any]:
    """Convert 2011-2014 TXT to raw Excel and generate 2015-May 2026 synthetic workbooks."""
    excel_dir.mkdir(parents=True, exist_ok=True)
    audit_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load original UCI TXT (preserving every original value untouched)
    df_orig = pd.read_csv(
        txt_path,
        sep=";",
        decimal=",",
        quotechar='"',
        parse_dates=[0],
        low_memory=False,
    )
    orig_ts_col = df_orig.columns[0]
    df_orig = df_orig.rename(columns={orig_ts_col: "Timestamp"})
    df_orig["Timestamp"] = pd.to_datetime(df_orig["Timestamp"])
    customer_ids = [c for c in df_orig.columns if c != "Timestamp"]
    n_cust = len(customer_ids)
    all_columns = ["Timestamp", *customer_ids, "Data_Source"]

    orig_values = df_orig[customer_ids].to_numpy(dtype=np.float64)
    orig_ts = df_orig["Timestamp"]

    # Build donor pools from 2013-01-01 to 2014-12-31 (all 370 meters active)
    donor_mask = (orig_ts >= "2013-01-01 00:00:00") & (orig_ts <= "2014-12-31 23:45:00")
    donor_df = df_orig.loc[donor_mask].copy()
    donor_df["date"] = donor_df["Timestamp"].dt.date
    donor_pools: dict[tuple[int, bool], list[np.ndarray]] = {}
    for _, grp in donor_df.groupby("date", sort=True):
        if len(grp) != 96:
            continue
        first_dt = grp["Timestamp"].iloc[0]
        key = (_season_index(int(first_dt.month)), int(first_dt.dayofweek) >= 5)
        donor_pools.setdefault(key, []).append(grp[customer_ids].to_numpy(dtype=np.float64))

    rng = np.random.default_rng(seed)
    # Customer-specific synthetic annual growth rates (~1.1% mean, std 0.5%, bounded)
    cust_annual_growth = rng.normal(loc=0.011, scale=0.005, size=n_cust)
    cust_annual_growth = np.clip(cust_annual_growth, -0.005, 0.025)
    cust_means_2013_14 = np.mean(donor_df[customer_ids].to_numpy(dtype=np.float64), axis=0)
    cust_means_2013_14 = np.maximum(cust_means_2013_14, 1.0)

    workbook_metas: list[WorkbookMetadata] = []
    anomaly_records: list[dict[str, Any]] = []

    # Helper to compute reconciliation checksum on original 2011-2014 data
    reconcile_summary: list[dict[str, Any]] = []

    # 2. Export 2011-2014 real historical workbooks (ZERO synthetic data, ZERO injected errors)
    for year in (2011, 2012, 2013, 2014):
        mask = orig_ts.dt.year == year
        # Include 2015-01-01 00:00:00 in 2014 or 2015? Keep strict calendar years,
        # and include 2015-01-01 00:00:00 as the first row of 2015 tagged real_historical!
        sub_ts = orig_ts.loc[mask].dt.strftime("%Y-%m-%d %H:%M:%S").tolist()
        sub_mat = orig_values[mask.to_numpy()]
        sub_sources = ["real_historical"] * len(sub_ts)

        wb_name = f"GridSmart_Raw_{year}.xlsx"
        wb_path = excel_dir / wb_name
        _write_xlsx_streaming(wb_path, all_columns, sub_ts, sub_mat, sub_sources)

        meta = WorkbookMetadata(
            workbook_name=wb_name,
            start_date=sub_ts[0],
            end_date=sub_ts[-1],
            actual_record_count=len(sub_ts),
            customer_count=n_cust,
            data_frequency="15min",
            data_source="real_historical",
            file_size_bytes=wb_path.stat().st_size,
            sha256_checksum=_sha256_file(wb_path),
        )
        workbook_metas.append(meta)
        reconcile_summary.append(
            {
                "workbook": wb_name,
                "rows": len(sub_ts),
                "txt_sum_kw": round(float(np.sum(sub_mat)), 4),
            }
        )

    # Persistent AR(1) state across synthetic years 2015-2026
    comm_ar = 0.0
    cust_ar = np.zeros(n_cust, dtype=np.float64)

    # 3. Generate 2015..2026 (Jan-May) synthetic workbooks with controlled raw anomalies
    year_ranges: list[tuple[int, str, str, str]] = [
        (y, f"{y}-01-01 00:15:00", f"{y}-12-31 23:45:00", f"GridSmart_Raw_{y}.xlsx")
        for y in range(2015, 2026)
    ]
    year_ranges.append(
        (2026, "2026-01-01 00:15:00", "2026-05-31 23:45:00", "GridSmart_Raw_2026_Jan_May.xlsx")
    )

    for year, start_str, end_str, wb_name in year_ranges:
        grid_ts = pd.date_range(start=start_str, end=end_str, freq="15min")
        n_synth = len(grid_ts)
        synth_mat = np.zeros((n_synth, n_cust), dtype=np.float64)

        # Generate day-by-day using seasonal-weekday block bootstrap + AR(1) + trend
        day_dates = sorted({ts.date() for ts in grid_ts})
        pos = 0
        for d in day_dates:
            day_mask = grid_ts.date == d
            slots = int(np.sum(day_mask))
            dt_ref = datetime(d.year, d.month, d.day)
            pool = donor_pools[(_season_index(d.month), dt_ref.weekday() >= 5)]
            donor_block = pool[int(rng.integers(0, len(pool)))]

            # Update community & customer AR(1) multipliers for day-to-day variability
            comm_ar = 0.85 * comm_ar + float(rng.normal(0.0, 0.045))
            cust_ar = 0.70 * cust_ar + rng.normal(0.0, 0.055, size=n_cust)
            day_comm_mult = float(np.clip(1.0 + comm_ar, 0.82, 1.22))
            day_cust_mult = np.clip(1.0 + cust_ar, 0.78, 1.25)

            # Occasional legitimate extreme demand day (1.5% probability)
            if rng.random() < 0.015:
                day_comm_mult *= float(rng.uniform(1.07, 1.14))

            # Bounded long-term synthetic trend anchored to 2014
            years_since_2014 = (d.year - 2014) + (d.timetuple().tm_yday / 365.25)
            trend_mult = np.clip(1.0 + cust_annual_growth * years_since_2014, 0.92, 1.25)

            # Intra-day micro-noise (keeps hourly predictions non-trivial!)
            micro_noise = rng.normal(1.0, 0.025, size=(slots, n_cust))
            block = donor_block[:slots] * day_comm_mult * day_cust_mult * trend_mult * micro_noise
            synth_mat[pos : pos + slots] = np.round(np.maximum(block, 0.0), 4)
            pos += slots

        # Prepend the single real boundary row 2015-01-01 00:00:00 to 2015 workbook
        if year == 2015:
            boundary_mask = orig_ts == "2015-01-01 00:00:00"
            if boundary_mask.any():
                b_vals = orig_values[boundary_mask.to_numpy()]
                synth_mat = np.vstack([b_vals, synth_mat])
                grid_ts = pd.DatetimeIndex([pd.Timestamp("2015-01-01 00:00:00"), *grid_ts.tolist()])

        ts_strings = [ts.strftime("%Y-%m-%d %H:%M:%S") for ts in grid_ts]
        sources = ["synthetic_generated"] * len(ts_strings)
        protected_rows = set()
        if year == 2015 and ts_strings[0] == "2015-01-01 00:00:00":
            sources[0] = "real_historical"
            protected_rows.add(0)

        # 4. Inject documented, reproducible raw anomalies ONLY on synthetic rows
        n_rows_cur = len(ts_strings)
        overrides: dict[tuple[int, int], Any] = {}

        # (a) Meter outage block (12-24 consecutive NaNs on 2 random customers)
        for _ in range(2):
            r0 = int(rng.integers(100, max(101, n_rows_cur - 30)))
            c0 = int(rng.integers(0, n_cust))
            dur = int(rng.integers(12, 25))
            for rr in range(r0, r0 + dur):
                if rr not in protected_rows:
                    overrides[(rr, c0)] = np.nan
            anomaly_records.append(
                {
                    "workbook": wb_name,
                    "anomaly_type": "meter_outage_consecutive_missing",
                    "row_start": r0,
                    "duration_slots": dur,
                    "customer_id": customer_ids[c0],
                }
            )

        # (b) Isolated missing values (NaN), negative values, invalid strings, and sensor spikes
        for a_type, count in (
            ("missing_reading", 25),
            ("negative_value", 8),
            ("invalid_numeric_string", 6),
            ("isolated_sensor_spike", 8),
            ("valid_zero_drop", 10),
        ):
            for _ in range(count):
                rr = int(rng.integers(1, n_rows_cur))
                if rr in protected_rows:
                    continue
                cc = int(rng.integers(0, n_cust))
                if a_type == "missing_reading":
                    overrides[(rr, cc)] = np.nan
                elif a_type == "negative_value":
                    overrides[(rr, cc)] = round(float(-rng.uniform(5.0, 50.0)), 2)
                elif a_type == "invalid_numeric_string":
                    overrides[(rr, cc)] = "ERR_METER" if rng.random() < 0.5 else "N/A"
                elif a_type == "isolated_sensor_spike":
                    overrides[(rr, cc)] = round(
                        float(cust_means_2013_14[cc] * rng.uniform(4.5, 7.0)), 2
                    )
                else:
                    overrides[(rr, cc)] = 0.0
                anomaly_records.append(
                    {
                        "workbook": wb_name,
                        "anomaly_type": a_type,
                        "row_index": rr,
                        "customer_id": customer_ids[cc],
                    }
                )

        # (c) Timestamp format inconsistency on 4 synthetic rows (%Y/%m/%d %H:%M)
        for _ in range(4):
            rr = int(rng.integers(1, n_rows_cur))
            if rr not in protected_rows:
                dt_obj = grid_ts[rr]
                ts_strings[rr] = dt_obj.strftime("%Y/%m/%d %H:%M")
                anomaly_records.append(
                    {
                        "workbook": wb_name,
                        "anomaly_type": "timestamp_format_slash",
                        "row_index": rr,
                        "raw_timestamp": ts_strings[rr],
                    }
                )

        # (d) Row-level structural issues: drop 4, duplicate 4 (2 conflicting), swap 2 pairs
        drop_indices = {
            int(x) for x in rng.choice(range(10, n_rows_cur - 10), size=4, replace=False)
        }
        dup_indices = [
            int(x)
            for x in rng.choice(range(10, n_rows_cur - 10), size=4, replace=False)
            if int(x) not in drop_indices
        ]

        final_ts: list[str] = []
        final_rows: list[np.ndarray] = []
        final_sources: list[str] = []
        final_overrides: dict[tuple[int, int], Any] = {}

        row_overrides_by_orig: dict[int, dict[int, Any]] = {}
        for (r_i, c_i), val in overrides.items():
            row_overrides_by_orig.setdefault(r_i, {})[c_i] = val

        out_r = 0
        for r_i in range(n_rows_cur):
            if r_i in drop_indices:
                anomaly_records.append(
                    {
                        "workbook": wb_name,
                        "anomaly_type": "missing_timestamp_interval",
                        "timestamp": ts_strings[r_i],
                    }
                )
                continue
            final_ts.append(ts_strings[r_i])
            final_rows.append(synth_mat[r_i])
            final_sources.append(sources[r_i])
            if r_i in row_overrides_by_orig:
                for c_i, val in row_overrides_by_orig[r_i].items():
                    final_overrides[(out_r, c_i)] = val
            out_r += 1

            if r_i in dup_indices:
                final_ts.append(ts_strings[r_i])
                dup_vec = synth_mat[r_i].copy()
                is_conflicting = len(dup_indices) > 0 and dup_indices.index(r_i) < 2
                if is_conflicting:
                    dup_vec[0] = round(float(dup_vec[0] * 1.35 + 10.0), 2)
                final_rows.append(dup_vec)
                final_sources.append(sources[r_i])
                anomaly_records.append(
                    {
                        "workbook": wb_name,
                        "anomaly_type": (
                            "conflicting_duplicate_timestamp"
                            if is_conflicting
                            else "exact_duplicate_timestamp"
                        ),
                        "timestamp": ts_strings[r_i],
                    }
                )
                out_r += 1

        # Swap 2 adjacent synthetic rows to simulate unordered records
        for swap_idx in (50, 120):
            if swap_idx + 1 < len(final_ts) and final_sources[swap_idx] == "synthetic_generated":
                final_ts[swap_idx], final_ts[swap_idx + 1] = (
                    final_ts[swap_idx + 1],
                    final_ts[swap_idx],
                )
                final_rows[swap_idx], final_rows[swap_idx + 1] = (
                    final_rows[swap_idx + 1],
                    final_rows[swap_idx],
                )
                anomaly_records.append(
                    {
                        "workbook": wb_name,
                        "anomaly_type": "unordered_row_swap",
                        "row_index": swap_idx,
                    }
                )

        final_mat = np.vstack(final_rows)
        wb_path = excel_dir / wb_name
        _write_xlsx_streaming(
            wb_path, all_columns, final_ts, final_mat, final_sources, final_overrides
        )

        data_source_label = (
            "mixed_boundary_2015_01_01_real_plus_synthetic"
            if year == 2015
            else "synthetic_generated"
        )
        meta = WorkbookMetadata(
            workbook_name=wb_name,
            start_date=final_ts[0],
            end_date=final_ts[-1],
            actual_record_count=len(final_ts),
            customer_count=n_cust,
            data_frequency="15min",
            data_source=data_source_label,
            file_size_bytes=wb_path.stat().st_size,
            sha256_checksum=_sha256_file(wb_path),
        )
        workbook_metas.append(meta)
        size_mb = meta.file_size_bytes / (1024 * 1024)
        print(f"Exported {wb_name}: {len(final_ts)} rows ({size_mb:.1f} MB)")

    # 5. Write GridSmart_Dataset_Index.xlsx
    index_path = excel_dir / "GridSmart_Dataset_Index.xlsx"
    idx_df = pd.DataFrame([m.__dict__ for m in workbook_metas])
    idx_df.to_excel(index_path, index=False, sheet_name="DatasetIndex")

    # 6. Write ZIP archive of all raw Excel workbooks + index
    zip_path = excel_dir / "GridSmart_Raw_Excel_2011_2026.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for m in workbook_metas:
            zf.write(excel_dir / m.workbook_name, arcname=m.workbook_name)
        zf.write(index_path, arcname=index_path.name)

    # 7. Save Anomaly Manifest & Build Summary (independent of cleaning)
    pd.DataFrame(anomaly_records).to_csv(audit_dir / "synthetic_anomaly_manifest.csv", index=False)
    (audit_dir / "synthetic_anomaly_manifest.json").write_text(
        json.dumps(
            {
                "seed": seed,
                "total_injected_anomalies": len(anomaly_records),
                "workbooks": [m.__dict__ for m in workbook_metas],
                "real_txt_reconciliation": reconcile_summary,
                "zip_archive": str(zip_path),
                "zip_size_mb": round(zip_path.stat().st_size / (1024 * 1024), 2),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    return {
        "workbooks_created": len(workbook_metas),
        "total_anomalies": len(anomaly_records),
        "index_path": str(index_path),
        "zip_path": str(zip_path),
    }
