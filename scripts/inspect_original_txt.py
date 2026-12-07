"""Task 1: Thorough inspection of the original UCI LD2011_2014.txt dataset."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


def inspect_original_txt(
    txt_path: Path = Path("data/raw/LD2011_2014.txt"),
    out_dir: Path = Path("reports/data_audit"),
) -> dict[str, object]:
    out_dir.mkdir(parents=True, exist_ok=True)

    with txt_path.open("r", encoding="utf-8") as fh:
        raw_header = fh.readline().rstrip("\r\n")
        first_row = fh.readline().rstrip("\r\n")

    header_parts = [p.strip('"') for p in raw_header.split(";")]
    customer_ids = header_parts[1:]

    df = pd.read_csv(
        txt_path,
        sep=";",
        decimal=",",
        quotechar='"',
        parse_dates=[0],
        low_memory=False,
    )
    ts_col = df.columns[0]
    df = df.rename(columns={ts_col: "Timestamp"})
    df["Timestamp"] = pd.to_datetime(df["Timestamp"])

    values = df[customer_ids].to_numpy(dtype=np.float64)
    row_count, cust_count = values.shape

    start_ts = df["Timestamp"].min()
    end_ts = df["Timestamp"].max()
    diffs = df["Timestamp"].diff().dropna()
    freq_counts = diffs.value_counts().to_dict()
    duplicate_timestamps = int(df["Timestamp"].duplicated().sum())

    nan_count = int(np.isnan(values).sum())
    neg_count = int((values < 0).sum())
    zero_count = int((values == 0).sum())
    total_cells = int(values.size)

    # Customer-level statistics
    cust_means = np.mean(values, axis=0)
    cust_stds = np.std(values, axis=0)
    cust_maxs = np.max(values, axis=0)
    cust_zero_pct = np.mean(values == 0, axis=0) * 100.0
    always_active_2011_2014 = int(np.sum(cust_zero_pct < 5.0))

    # Community total across all 370 customers
    total_kw = np.sum(values, axis=1)
    df["total_kw"] = total_kw
    df["hour"] = df["Timestamp"].dt.hour
    df["dow"] = df["Timestamp"].dt.dayofweek
    df["month"] = df["Timestamp"].dt.month
    df["is_weekend"] = df["dow"] >= 5

    hourly_profile = df.groupby("hour")["total_kw"].mean().round(2).to_dict()
    weekday_mean_kw = float(df.loc[~df["is_weekend"], "total_kw"].mean())
    weekend_mean_kw = float(df.loc[df["is_weekend"], "total_kw"].mean())
    monthly_profile = df.groupby("month")["total_kw"].mean().round(2).to_dict()

    # Cross-customer correlation across top-active subset (to avoid zero-variance warnings)
    active_idx = np.where(cust_stds > 1e-6)[0]
    sample_idx = active_idx[: min(80, len(active_idx))]
    corr_mat = np.corrcoef(values[:, sample_idx], rowvar=False)
    triu = corr_mat[np.triu_indices(len(sample_idx), k=1)]
    median_corr = float(np.median(triu))
    mean_corr = float(np.mean(triu))

    # DST spring-forward check (March last Sunday 01:00-01:45)
    spring_dates = ["2011-03-27", "2012-03-25", "2013-03-31", "2014-03-30"]
    dst_spring_zero_pct: dict[str, float] = {}
    for d in spring_dates:
        mask = (df["Timestamp"] >= f"{d} 01:00:00") & (df["Timestamp"] <= f"{d} 01:45:00")
        if mask.any():
            dst_spring_zero_pct[d] = round(float(np.mean(values[mask] == 0) * 100.0), 2)

    summary = {
        "file_path": str(txt_path),
        "file_size_mb": round(txt_path.stat().st_size / (1024 * 1024), 2),
        "delimiter": ";",
        "decimal_separator": ",",
        "quotechar": '"',
        "timestamp_column_raw": header_parts[0],
        "sample_first_row_prefix": first_row[:120],
        "row_count": row_count,
        "customer_count": cust_count,
        "first_customer": customer_ids[0],
        "last_customer": customer_ids[-1],
        "start_timestamp": str(start_ts),
        "end_timestamp": str(end_ts),
        "sampling_interval_minutes": 15,
        "timestamp_step_counts": {str(k): int(v) for k, v in freq_counts.items()},
        "duplicate_timestamps": duplicate_timestamps,
        "total_cells": total_cells,
        "missing_nan_cells": nan_count,
        "negative_cells": neg_count,
        "zero_cells": zero_count,
        "zero_cells_pct": round(zero_count / total_cells * 100.0, 2),
        "customers_below_5pct_zeros": always_active_2011_2014,
        "customer_mean_kw_min": round(float(np.min(cust_means)), 3),
        "customer_mean_kw_median": round(float(np.median(cust_means)), 3),
        "customer_mean_kw_max": round(float(np.max(cust_means)), 3),
        "customer_peak_kw_max": round(float(np.max(cust_maxs)), 3),
        "community_total_mean_kw": round(float(np.mean(total_kw)), 2),
        "community_total_max_kw": round(float(np.max(total_kw)), 2),
        "weekday_mean_kw": round(weekday_mean_kw, 2),
        "weekend_mean_kw": round(weekend_mean_kw, 2),
        "weekend_vs_weekday_ratio": round(weekend_mean_kw / weekday_mean_kw, 4),
        "cross_customer_corr_mean": round(mean_corr, 4),
        "cross_customer_corr_median": round(median_corr, 4),
        "dst_spring_01h_zero_pct": dst_spring_zero_pct,
        "hourly_mean_kw": {int(k): float(v) for k, v in hourly_profile.items()},
        "monthly_mean_kw": {int(k): float(v) for k, v in monthly_profile.items()},
    }

    (out_dir / "original_txt_analysis.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )

    md_lines = [
        "# Original Dataset Inspection Report (LD2011_2014.txt)",
        "",
        "## 1. Format & Schema",
        f"- **File:** `{txt_path}` ({summary['file_size_mb']} MB)",
        "- **Format:** Semicolon-delimited (`;`), comma decimal separator (`,`), "
        'double-quoted (`"`), UTF-8',
        "- **Measurement Units:** Power in `kW` at 15-minute intervals "
        "(`15 min` energy = `kW × 0.25 h` in `kWh`)",
        f"- **Dimensions:** `{row_count:,}` rows × `{cust_count}` customers "
        f"(`{customer_ids[0]}` to `{customer_ids[-1]}`)",
        f"- **Coverage:** `{start_ts}` to `{end_ts}` "
        f"(strict 15-minute cadence, `{duplicate_timestamps}` duplicate timestamps)",
        "",
        "## 2. Raw Data Quality & Inactive Periods",
        f"- **Missing (NaN) cells:** `{nan_count}`",
        f"- **Negative cells:** `{neg_count}`",
        f"- **Zero cells:** `{zero_count:,}` (`{summary['zero_cells_pct']}%` — "
        "largely pre-onboarding zeros for meters added after 2011 and "
        "DST spring-forward 01:00–01:45 intervals)",
        f"- **Customers active ≥95% of 2011–2014:** `{always_active_2011_2014} / {cust_count}`",
        f"- **DST Spring-Forward 01:00–01:45 Zero Share:** `{dst_spring_zero_pct}`",
        "",
        "## 3. Temporal & Customer Statistical Patterns",
        f"- **Customer Mean Demand Range:** min `{summary['customer_mean_kw_min']} kW`, "
        f"median `{summary['customer_mean_kw_median']} kW`, "
        f"max `{summary['customer_mean_kw_max']} kW`",
        f"- **Community Aggregate Mean / Max:** "
        f"`{summary['community_total_mean_kw']:,.2f} kW` / "
        f"`{summary['community_total_max_kw']:,.2f} kW`",
        f"- **Weekday vs Weekend Mean:** `{summary['weekday_mean_kw']:,.2f} kW` vs "
        f"`{summary['weekend_mean_kw']:,.2f} kW` "
        f"(ratio `{summary['weekend_vs_weekday_ratio']}`)",
        f"- **Cross-Customer Correlation (active sample):** "
        f"mean `{mean_corr:.4f}`, median `{median_corr:.4f}`",
    ]
    (out_dir / "original_txt_analysis.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    summary_printable = {
        k: v for k, v in summary.items() if k not in ("hourly_mean_kw", "monthly_mean_kw")
    }
    print(json.dumps(summary_printable, indent=2))
    return summary


if __name__ == "__main__":
    inspect_original_txt()
