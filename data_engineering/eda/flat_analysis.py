"""Graphs 7 to 9 — 200-Flat Building Heatmap, House Area Scatter & Peak Contributors."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from data_engineering.eda.plot_utils import COLORS, apply_academic_style, make_finding, save_figure


def run_flat_analysis(
    *,
    flats_path: Path,
    hourly_flat_path: Path,
    hourly_building_path: Path,
    graphs_dir: Path,
) -> list[dict[str, Any]]:
    """Generate Graphs 7–9 across all 200 flats."""
    apply_academic_style()
    flats = pd.read_parquet(flats_path).copy()
    hflat = pd.read_parquet(hourly_flat_path).copy()
    hbld = pd.read_parquet(hourly_building_path).copy()

    findings: list[dict[str, Any]] = []

    # Compute average daily kWh per flat over the full cleaned period
    flat_stats = hflat.groupby("Flat_ID", as_index=False).agg(
        total_kwh=("energy_kwh", "sum"),
        hours=("timestamp_start", "count"),
        mean_kw=("avg_power_kw", "mean"),
    )
    flat_stats["avg_daily_kwh"] = flat_stats["total_kwh"] / (flat_stats["hours"] / 24.0)
    merged = flats.merge(flat_stats, on="Flat_ID", how="left")

    # ── Graph 7: Electricity Consumption Across All 200 Flats (20x10 Heatmap) ──
    merged["unit_idx"] = merged["Flat_Number"].astype(str).str[-2:].astype(int)
    grid_df = merged.pivot(index="Floor_Number", columns="unit_idx", values="avg_daily_kwh")
    grid_df = grid_df.sort_index(ascending=False)  # Floor 20 at top, Floor 1 at bottom
    num_df = merged.pivot(
        index="Floor_Number", columns="unit_idx", values="Flat_Number"
    ).sort_index(ascending=False)

    fig, ax = plt.subplots(figsize=(12, 9.5))
    im = ax.imshow(grid_df.to_numpy(dtype=np.float64), aspect="auto", cmap="YlGnBu")
    ax.set_yticks(range(20))
    ax.set_yticklabels([f"Floor {int(f)}" for f in grid_df.index], fontsize=8.5)
    ax.set_xticks(range(10))
    ax.set_xticklabels([f"Unit {u:02d}" for u in grid_df.columns], fontsize=8.5)
    ax.set_title("Graph 7 — Average Daily Electricity Consumption Across All 200 Flats (kWh/day)")

    vals = grid_df.to_numpy(dtype=np.float64)
    thresh = float(np.nanpercentile(vals, 65))
    for r_i in range(20):
        for c_i in range(10):
            fn = str(num_df.iloc[r_i, c_i])
            v = vals[r_i, c_i]
            txt_color = "white" if v >= thresh else "#0F172A"
            ax.text(
                c_i,
                r_i,
                f"{fn}\n{v:.1f}",
                ha="center",
                va="center",
                fontsize=6.8,
                color=txt_color,
                fontweight="semibold",
            )
    cbar = fig.colorbar(im, ax=ax, pad=0.02)
    cbar.set_label("Average Daily Consumption (kWh/day)")
    g7_path = save_figure(fig, graphs_dir / "07_building_flat_heatmap.png")

    top_flat = merged.loc[merged["avg_daily_kwh"].idxmax()]
    bot_flat = merged.loc[merged["avg_daily_kwh"].idxmin()]
    findings.append(
        make_finding(
            graph_id=7,
            slug="07_building_flat_heatmap",
            title="Electricity Consumption Across All 200 Flats",
            question="How does electricity consumption differ across the entire residential building?",
            purpose="Visualize flat-by-flat energy heterogeneity across all 20 floors × 10 units.",
            columns_used=[
                "flats_master[Flat_Number, Floor_Number]",
                "hourly_flat_consumption[Flat_ID, energy_kwh]",
            ],
            graph_path=g7_path,
            metrics={
                "total_flats": int(len(merged)),
                "mean_flat_daily_kwh": round(float(merged["avg_daily_kwh"].mean()), 2),
                "max_flat": str(top_flat["Flat_Number"]),
                "max_flat_daily_kwh": round(float(top_flat["avg_daily_kwh"]), 2),
                "min_flat": str(bot_flat["Flat_Number"]),
                "min_flat_daily_kwh": round(float(bot_flat["avg_daily_kwh"]), 2),
            },
            interpretation=(
                f"Average daily consumption varies from {bot_flat['avg_daily_kwh']:.2f} kWh/day "
                f"(Flat {bot_flat['Flat_Number']}) to {top_flat['avg_daily_kwh']:.2f} kWh/day "
                f"(Flat {top_flat['Flat_Number']}), with a building-wide flat mean of "
                f"{merged['avg_daily_kwh'].mean():.2f} kWh/day."
            ),
            relevance=(
                "Strong inter-flat variance proves why GridSmart provides individual flat-level "
                "forecasting and flat-specific MILP scheduling rather than uniform rules."
            ),
            conclusion=(
                "Targeting high-consumption flats yields substantially greater peak shaving than treating all 200 flats identically."
            ),
        )
    )

    # ── Graph 8: House Area vs Electricity Consumption ────────────────────────
    x_area = merged["House_Area_sqft"].to_numpy(dtype=np.float64)
    y_kwh = merged["avg_daily_kwh"].to_numpy(dtype=np.float64)
    corr = float(np.corrcoef(x_area, y_kwh)[0, 1])
    slope, intercept = np.polyfit(x_area, y_kwh, 1)

    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    type_palette = {
        "1 BHK": "#64748B",
        "2 BHK": COLORS["primary_blue"],
        "3 BHK": COLORS["secondary_green"],
        "4 BHK": COLORS["peak_orange"],
    }
    for ftype in ["1 BHK", "2 BHK", "3 BHK", "4 BHK"]:
        sub = merged[merged["Flat_Type"] == ftype]
        if not sub.empty:
            ax.scatter(
                sub["House_Area_sqft"],
                sub["avg_daily_kwh"],
                color=type_palette[ftype],
                alpha=0.82,
                s=38,
                label=f"{ftype} (n={len(sub)})",
            )
    x_line = np.linspace(x_area.min(), x_area.max(), 100)
    ax.plot(
        x_line,
        slope * x_line + intercept,
        color=COLORS["dark_text"],
        linewidth=2.0,
        linestyle="--",
        label=f"Linear Trend (r = {corr:.3f})",
    )
    ax.set_xlabel("House Area (sq.ft.)")
    ax.set_ylabel("Average Daily Electricity Consumption (kWh/day)")
    ax.set_title(f"Graph 8 — House Area vs Average Daily Consumption (200 Flats, r = {corr:.3f})")
    ax.grid(True)
    ax.legend(loc="upper left")
    g8_path = save_figure(fig, graphs_dir / "08_area_vs_consumption.png")

    findings.append(
        make_finding(
            graph_id=8,
            slug="08_area_vs_consumption",
            title="House Area vs Electricity Consumption",
            question="Does the size of a flat influence its electricity consumption?",
            purpose="Test whether floor area and flat type explain cross-flat consumption differences.",
            columns_used=[
                "flats_master[House_Area_sqft, Flat_Type]",
                "hourly_flat_consumption[energy_kwh]",
            ],
            graph_path=g8_path,
            metrics={
                "pearson_r": round(corr, 4),
                "linear_slope_kwh_per_100sqft": round(float(slope * 100.0), 3),
                "area_min_sqft": int(x_area.min()),
                "area_max_sqft": int(x_area.max()),
            },
            interpretation=(
                f"House area shows a positive correlation (r = {corr:.3f}) with daily consumption "
                f"(+{slope * 100:.2f} kWh/day per additional 100 sq.ft.), though flats of similar size "
                "still vary due to occupant count and appliance ownership."
            ),
            relevance=(
                "Justifies House_Area_sqft and flat_type_code as non-PII structural features in the "
                "shared 200-flat XGBoost model."
            ),
            conclusion=(
                "Larger flats tend to consume more electricity, making house area a strong structural predictor alongside historical lags."
            ),
        )
    )

    # ── Graph 9: Top 10 Flats Contributing to Building Peak Demand ────────────
    pk_bld_row = hbld.loc[hbld["total_power_kw"].idxmax()]
    pk_ts = pk_bld_row["timestamp_start"]
    pk_total_kw = float(pk_bld_row["total_power_kw"])

    at_peak = hflat[hflat["timestamp_start"] == pk_ts].copy()
    at_peak["share_pct"] = at_peak["avg_power_kw"] / max(1e-6, pk_total_kw) * 100.0
    top10 = at_peak.sort_values("avg_power_kw", ascending=False).head(10).iloc[::-1]

    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    bars = ax.barh(
        [f"Flat {fn}" for fn in top10["Flat_Number"]],
        top10["avg_power_kw"],
        color=COLORS["peak_orange"],
        alpha=0.9,
    )
    for bar, (_, row) in zip(bars, top10.iterrows(), strict=True):
        ax.text(
            bar.get_width() + 0.08,
            bar.get_y() + bar.get_height() / 2,
            f"{row['avg_power_kw']:.2f} kW ({row['share_pct']:.2f}%)",
            va="center",
            fontsize=9,
            color=COLORS["dark_text"],
        )
    ax.set_xlabel("Demand at Building Peak Timestamp (kW)")
    ax.set_ylabel("Flat Number")
    ax.set_xlim(0, float(top10["avg_power_kw"].max()) * 1.25)
    ax.set_title(
        f"Graph 9 — Top 10 Flats at Building Peak ({str(pk_ts)[:16]} · Total {pk_total_kw:.2f} kW)"
    )
    ax.grid(axis="x")
    g9_path = save_figure(fig, graphs_dir / "09_peak_contributing_flats.png")

    top10_sum_kw = float(top10["avg_power_kw"].sum())
    top10_share_pct = float(top10["share_pct"].sum())
    findings.append(
        make_finding(
            graph_id=9,
            slug="09_peak_contributing_flats",
            title="Top 10 Flats Contributing to Peak Demand",
            question="Which flats contribute most to the building's maximum electricity demand?",
            purpose="Identify exact flat contributors at the single building-wide maximum timestamp.",
            columns_used=[
                "hourly_building_consumption[timestamp_start, total_power_kw]",
                "hourly_flat_consumption[timestamp_start, Flat_Number, avg_power_kw]",
            ],
            graph_path=g9_path,
            metrics={
                "building_peak_timestamp": str(pk_ts),
                "building_peak_kw": round(pk_total_kw, 2),
                "top_flat_at_peak": str(top10.iloc[-1]["Flat_Number"]),
                "top_flat_kw": round(float(top10.iloc[-1]["avg_power_kw"]), 2),
                "top10_combined_kw": round(top10_sum_kw, 2),
                "top10_combined_share_pct": round(top10_share_pct, 2),
            },
            interpretation=(
                f"At the building's maximum recorded peak ({pk_total_kw:.2f} kW on {str(pk_ts)[:16]}), "
                f"the top 10 flats (5% of the building) accounted for {top10_sum_kw:.2f} kW "
                f"({top10_share_pct:.2f}% of total building demand), led by Flat {top10.iloc[-1]['Flat_Number']} "
                f"({top10.iloc[-1]['avg_power_kw']:.2f} kW)."
            ),
            relevance=(
                "Confirms that simultaneous coincidence of high-load appliances in a small subset of flats "
                "drives building peaks, which MILP coordination resolves."
            ),
            conclusion=(
                "Coordinating flexible devices across peak-contributing flats achieves significant peak shaving without restricting essential loads."
            ),
        )
    )

    return findings
