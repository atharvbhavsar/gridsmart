"""Graphs 13 and 14 — Training-Period Feature Correlation & Demand Autocorrelation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from data_engineering.eda.plot_utils import COLORS, apply_academic_style, make_finding, save_figure


def run_feature_analysis(
    *,
    flats_path: Path,
    hourly_flat_path: Path,
    hourly_building_path: Path,
    eval_summary_path: Path,
    graphs_dir: Path,
) -> list[dict[str, Any]]:
    """Generate Graphs 13–14 strictly from the training split (zero test leakage, zero PII)."""
    apply_academic_style()
    es = json.loads(eval_summary_path.read_text(encoding="utf-8"))
    train_end_str = str(es["dataset_splits"]["train_range"]).split(" to ")[1]
    train_end = pd.Timestamp(train_end_str)

    flats = pd.read_parquet(flats_path).copy()
    hflat = pd.read_parquet(hourly_flat_path).copy()
    hbld = pd.read_parquet(hourly_building_path).copy()

    # Strictly training period ONLY
    hflat["ts"] = pd.to_datetime(hflat["timestamp_start"])
    hflat_tr = hflat[hflat["ts"] <= train_end].sort_values(["Flat_ID", "ts"]).copy()

    hflat_tr["lag_1h"] = hflat_tr.groupby("Flat_ID")["avg_power_kw"].shift(1)
    hflat_tr["lag_24h"] = hflat_tr.groupby("Flat_ID")["avg_power_kw"].shift(24)
    hflat_tr["lag_168h"] = hflat_tr.groupby("Flat_ID")["avg_power_kw"].shift(168)
    hflat_tr["roll_mean_24h"] = hflat_tr.groupby("Flat_ID")["avg_power_kw"].transform(
        lambda s: s.shift(1).rolling(24).mean()
    )
    hflat_tr["roll_mean_168h"] = hflat_tr.groupby("Flat_ID")["avg_power_kw"].transform(
        lambda s: s.shift(1).rolling(168).mean()
    )

    meta_cols = [
        "Flat_ID",
        "House_Area_sqft",
        "Number_of_Occupants",
        "Total_Registered_Appliances",
        "Total_Connected_Load_kW",
    ]
    merged_tr = hflat_tr.merge(flats[meta_cols], on="Flat_ID", how="left").dropna()

    feat_rename = {
        "avg_power_kw": "Demand (kW)",
        "House_Area_sqft": "House Area",
        "Number_of_Occupants": "Occupants",
        "Total_Registered_Appliances": "Appliances",
        "Total_Connected_Load_kW": "Connected kW",
        "lag_1h": "Lag 1h",
        "lag_24h": "Lag 24h",
        "lag_168h": "Lag 168h",
        "roll_mean_24h": "Roll Mean 24h",
        "roll_mean_168h": "Roll Mean 168h",
    }
    corr_df = merged_tr[list(feat_rename.keys())].rename(columns=feat_rename).corr()

    fig, ax = plt.subplots(figsize=(10.2, 8.2))
    im = ax.imshow(corr_df.to_numpy(), cmap="RdBu_r", vmin=-1.0, vmax=1.0)
    labels = list(corr_df.columns)
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=35, ha="right", fontsize=9)
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels, fontsize=9)
    ax.set_title(
        "Graph 13 — Training-Period Feature Correlation Matrix (Zero PII, Zero Test Leakage)"
    )

    mat = corr_df.to_numpy()
    for i in range(len(labels)):
        for j in range(len(labels)):
            val = mat[i, j]
            txt_c = "white" if abs(val) > 0.55 else COLORS["dark_text"]
            ax.text(j, i, f"{val:.2f}", ha="center", va="center", fontsize=8, color=txt_c)
    cbar = fig.colorbar(im, ax=ax, pad=0.02)
    cbar.set_label("Pearson Correlation (r)")
    g13_path = save_figure(fig, graphs_dir / "13_feature_correlation.png")

    demand_corrs = {
        k: round(float(corr_df.loc["Demand (kW)", k]), 4) for k in labels if k != "Demand (kW)"
    }

    findings: list[dict[str, Any]] = [
        make_finding(
            graph_id=13,
            slug="13_feature_correlation",
            title="Feature Correlation Analysis (Training Split)",
            question="Which available features are associated with electricity demand?",
            purpose="Evaluate non-PII structural and causal lag correlations strictly on training data.",
            columns_used=[
                "hourly_flat_consumption[avg_power_kw]",
                "flats_master[House_Area_sqft, Number_of_Occupants, Total_Registered_Appliances, Total_Connected_Load_kW]",
            ],
            graph_path=g13_path,
            metrics={
                "training_end_cutoff": str(train_end),
                "training_rows_analyzed": int(len(merged_tr)),
                "correlations_with_demand": demand_corrs,
            },
            interpretation=(
                f"Across {len(merged_tr):,} training-period flat-hour rows, causal lags correlate most "
                f"strongly with hourly demand (Lag 24h r = {demand_corrs['Lag 24h']:.3f}, "
                f"Lag 1h r = {demand_corrs['Lag 1h']:.3f}, Lag 168h r = {demand_corrs['Lag 168h']:.3f}), "
                f"while structural flat attributes (Connected Load r = {demand_corrs['Connected kW']:.3f}, "
                f"House Area r = {demand_corrs['House Area']:.3f}) capture cross-flat baseline scale."
            ),
            relevance=(
                "Directly justifies combining temporal lags with structural flat features (excluding PII) "
                "in our shared 200-flat and building forecasting models."
            ),
            conclusion=(
                "Lag features and non-PII flat properties provide strong, leakage-free predictive signal."
            ),
        )
    ]

    # ── Graph 14: Building Demand Autocorrelation (ACF up to 168h, Train Only) ─
    hbld["ts"] = pd.to_datetime(hbld["timestamp_start"])
    hbld_tr = hbld[hbld["ts"] <= train_end].sort_values("ts").reset_index(drop=True)
    series = hbld_tr["total_power_kw"].to_numpy(dtype=np.float64)
    series_centered = series - np.mean(series)
    denom = float(np.dot(series_centered, series_centered))

    max_lag = 168
    lags = np.arange(0, max_lag + 1)
    acf_vals = np.array(
        [
            1.0
            if k == 0
            else float(np.dot(series_centered[:-k], series_centered[k:]) / max(1e-9, denom))
            for k in lags
        ]
    )
    ci_bound = 1.96 / np.sqrt(len(series))

    fig, ax = plt.subplots(figsize=(11, 4.8))
    ax.bar(
        lags[1:], acf_vals[1:], width=0.75, color=COLORS["primary_blue"], alpha=0.75, label="ACF"
    )
    ax.axhline(
        ci_bound,
        color=COLORS["neutral_slate"],
        linestyle="--",
        linewidth=1.0,
        label="95% Confidence Bound",
    )
    ax.axhline(-ci_bound, color=COLORS["neutral_slate"], linestyle="--", linewidth=1.0)
    ax.axhline(0.0, color="#94A3B8", linewidth=0.8)

    key_lags = [1, 24, 48, 72, 168]
    for kl in key_lags:
        ax.scatter([kl], [acf_vals[kl]], color=COLORS["peak_orange"], s=55, zorder=5)
        ax.annotate(
            f"Lag {kl}h\n({acf_vals[kl]:.2f})",
            xy=(kl, acf_vals[kl]),
            xytext=(kl, acf_vals[kl] + 0.08),
            ha="center",
            fontsize=8.2,
            fontweight="bold",
            color=COLORS["peak_orange"],
        )

    ax.set_xlim(0, 173)
    ax.set_ylim(-0.45, 1.15)
    ax.set_xlabel("Lag (Hours)")
    ax.set_ylabel("Autocorrelation Coefficient (ACF)")
    ax.set_title(
        "Graph 14 — Building Electricity Demand Autocorrelation (Lags 1–168h, Training Split)"
    )
    ax.grid(True)
    ax.legend(loc="lower right")
    g14_path = save_figure(fig, graphs_dir / "14_autocorrelation.png")

    lag_metrics = {f"lag_{kl}h": round(float(acf_vals[kl]), 4) for kl in key_lags}
    findings.append(
        make_finding(
            graph_id=14,
            slug="14_autocorrelation",
            title="Electricity Demand Autocorrelation (ACF)",
            question="Does electricity demand repeat daily and weekly?",
            purpose="Measure hourly, 24-hour daily, and 168-hour weekly autocorrelation on training data.",
            columns_used=["hourly_building_consumption[timestamp_start, total_power_kw]"],
            graph_path=g14_path,
            metrics={
                "training_hours_analyzed": int(len(series)),
                "significance_bound_95pct": round(float(ci_bound), 4),
                **lag_metrics,
            },
            interpretation=(
                f"Building demand exhibits strong short-term persistence at Lag 1h (ACF = {lag_metrics['lag_1h']:.3f}) "
                f"and sharp periodic spikes at daily multiples: 24h ({lag_metrics['lag_24h']:.3f}), "
                f"48h ({lag_metrics['lag_48h']:.3f}), 72h ({lag_metrics['lag_72h']:.3f}), and weekly "
                f"168h ({lag_metrics['lag_168h']:.3f}), all far above the ±{ci_bound:.3f} significance band."
            ),
            relevance=(
                "Empirically validates lag_1h, lag_24h, lag_48h, lag_168h, roll_mean_24h, and roll_mean_168h "
                "as core predictors in the causal 24-hour forecasting pipeline."
            ),
            conclusion=(
                "Strong 24-hour and 168-hour periodicity confirms that historical lag features reliably support next-day demand prediction."
            ),
        )
    )

    return findings
