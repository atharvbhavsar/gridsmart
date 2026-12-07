"""Task 6: Statistical validation comparing real 2013-2014 vs synthetic 2015-2026 Excel data."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from gridsmart.ingestion.excel_loader import ingest_raw_excel_dataset


def validate_synthetic_vs_real(
    excel_dir: Path = Path("data/raw_excel"),
    out_dir: Path = Path("reports/data_audit"),
) -> dict[str, object]:
    out_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    df, ing_res = ingest_raw_excel_dataset(excel_dir)
    cust_cols = [c for c in df.columns if c not in ("Timestamp", "Data_Source")]

    # Compare 2013-2014 real active baseline vs 2015-2026 synthetic records
    valid_df = df.dropna(subset=["Timestamp"]).copy()
    real_df = valid_df[
        (valid_df["Data_Source"] == "real_historical") & (valid_df["Timestamp"] >= "2013-01-01")
    ]
    synth_df = valid_df[valid_df["Data_Source"] == "synthetic_generated"]

    def _stats(sub: pd.DataFrame) -> dict[str, object]:
        mat = sub[cust_cols].to_numpy(dtype=np.float64)
        total = np.nansum(np.maximum(mat, 0.0), axis=1)
        hourly = pd.DataFrame({"ts": sub["Timestamp"], "total": total})
        hourly["hour"] = hourly["ts"].dt.hour
        hourly["dow"] = hourly["ts"].dt.dayofweek
        hourly["month"] = hourly["ts"].dt.month

        # Lag-1 and Lag-96 (24h) autocorrelation on aggregate load
        s = pd.Series(total)
        ac_1 = float(s.autocorr(lag=1))
        ac_96 = float(s.autocorr(lag=96))

        # Cross-customer correlation on active sample
        sample = mat[:, :80]
        sample = np.nan_to_num(sample, nan=0.0)
        stds = np.std(sample, axis=0)
        active = sample[:, stds > 1e-6]
        cmat = np.corrcoef(active, rowvar=False)
        triu = cmat[np.triu_indices(active.shape[1], k=1)]

        return {
            "row_count": len(sub),
            "mean_kw": round(float(np.mean(total)), 2),
            "median_kw": round(float(np.median(total)), 2),
            "std_kw": round(float(np.std(total)), 2),
            "min_kw": round(float(np.min(total)), 2),
            "p95_kw": round(float(np.percentile(total, 95)), 2),
            "max_kw": round(float(np.max(total)), 2),
            "daily_energy_mean_kwh": round(float(np.mean(total) * 24.0), 2),
            "weekday_mean_kw": round(float(hourly.loc[hourly["dow"] < 5, "total"].mean()), 2),
            "weekend_mean_kw": round(float(hourly.loc[hourly["dow"] >= 5, "total"].mean()), 2),
            "autocorr_15m_lag1": round(ac_1, 4),
            "autocorr_24h_lag96": round(ac_96, 4),
            "cross_customer_corr_mean": round(float(np.mean(triu)), 4),
            "missing_nan_pct": round(float(np.isnan(mat).mean() * 100.0), 5),
            "hourly_profile": hourly.groupby("hour")["total"].mean().round(2).to_dict(),
            "monthly_profile": hourly.groupby("month")["total"].mean().round(2).to_dict(),
        }

    real_stats = _stats(real_df)
    synth_stats = _stats(synth_df)

    # Yearly mean progression check (verifying synthetic years are NOT identical copies)
    yearly_means = (
        valid_df.assign(
            year=valid_df["Timestamp"].dt.year,
            total_kw=np.nansum(
                np.maximum(valid_df[cust_cols].to_numpy(dtype=np.float64), 0.0), axis=1
            ),
        )
        .groupby("year")["total_kw"]
        .mean()
        .round(2)
        .to_dict()
    )

    # Real vs Synthetic comparison plots
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    hrs = list(range(24))
    axes[0].plot(
        hrs,
        [real_stats["hourly_profile"][h] / 1000.0 for h in hrs],
        label="Real (2013-2014)",
        linewidth=2,
    )
    axes[0].plot(
        hrs,
        [synth_stats["hourly_profile"][h] / 1000.0 for h in hrs],
        label="Synthetic (2015-2026)",
        linewidth=2,
        linestyle="--",
    )
    axes[0].set_title("Hourly Demand Profile: Real vs Synthetic")
    axes[0].set_xlabel("Hour of Day")
    axes[0].set_ylabel("Mean Demand (MW)")
    axes[0].legend()
    axes[0].grid(True, alpha=0.3)

    yrs = sorted(yearly_means.keys())
    axes[1].bar(
        [str(y) for y in yrs],
        [yearly_means[y] / 1000.0 for y in yrs],
        color=["#0F172A" if y <= 2014 else "#1D4ED8" for y in yrs],
    )
    axes[1].set_title("Annual Mean Community Demand (2011-2026)")
    axes[1].set_ylabel("Mean Demand (MW)")
    axes[1].tick_params(axis="x", rotation=45)
    axes[1].grid(True, axis="y", alpha=0.3)
    plt.tight_layout()
    fig_path = fig_dir / "real_vs_synthetic_comparison.png"
    plt.savefig(fig_path, dpi=150)
    plt.close(fig)

    report = {
        "ingestion_summary": {
            "total_rows": ing_res.total_rows,
            "customer_count": ing_res.customer_count,
            "invalid_timestamps": ing_res.total_invalid_timestamps,
            "invalid_numeric_cells": ing_res.total_invalid_numeric_cells,
        },
        "real_2013_2014": {
            k: v for k, v in real_stats.items() if k not in ("hourly_profile", "monthly_profile")
        },
        "synthetic_2015_2026": {
            k: v for k, v in synth_stats.items() if k not in ("hourly_profile", "monthly_profile")
        },
        "yearly_mean_kw": {int(k): float(v) for k, v in yearly_means.items()},
        "comparison_figure": str(fig_path),
    }
    (out_dir / "synthetic_validation_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )

    md = [
        "# Synthetic Data Statistical Validation Report (2015–May 2026 vs 2013–2014 Real)",
        "",
        "| Metric | Real (2013–2014) | Synthetic (2015–May 2026) |",
        "|---|---:|---:|",
        f"| Rows | {real_stats['row_count']:,} | {synth_stats['row_count']:,} |",
        f"| Mean Community Load (kW) | {real_stats['mean_kw']:,.2f} | "
        f"{synth_stats['mean_kw']:,.2f} |",
        f"| Median Community Load (kW) | {real_stats['median_kw']:,.2f} | "
        f"{synth_stats['median_kw']:,.2f} |",
        f"| Std Dev (kW) | {real_stats['std_kw']:,.2f} | {synth_stats['std_kw']:,.2f} |",
        f"| 95th Percentile (kW) | {real_stats['p95_kw']:,.2f} | {synth_stats['p95_kw']:,.2f} |",
        f"| Max Community Load (kW) | {real_stats['max_kw']:,.2f} | {synth_stats['max_kw']:,.2f} |",
        f"| Weekday / Weekend Mean (kW) | {real_stats['weekday_mean_kw']:,.0f} / "
        f"{real_stats['weekend_mean_kw']:,.0f} | "
        f"{synth_stats['weekday_mean_kw']:,.0f} / "
        f"{synth_stats['weekend_mean_kw']:,.0f} |",
        f"| 15-min Lag-1 Autocorrelation | {real_stats['autocorr_15m_lag1']} | "
        f"{synth_stats['autocorr_15m_lag1']} |",
        f"| 24h Lag-96 Autocorrelation | {real_stats['autocorr_24h_lag96']} | "
        f"{synth_stats['autocorr_24h_lag96']} |",
        f"| Cross-Customer Corr Mean | {real_stats['cross_customer_corr_mean']} | "
        f"{synth_stats['cross_customer_corr_mean']} |",
        "",
        f"Figure saved: `{fig_path}`",
    ]
    (out_dir / "synthetic_validation_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    validate_synthetic_vs_real()
