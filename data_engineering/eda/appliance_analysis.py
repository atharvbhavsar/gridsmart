"""Graphs 10 to 12 — Appliance Energy, Flexible vs Non-Flexible Donut & Peak Hours."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from data_engineering.eda.plot_utils import COLORS, apply_academic_style, make_finding, save_figure


def run_appliance_analysis(
    *,
    appliances_master_path: Path,
    appliance_ops_path: Path,
    hourly_building_path: Path,
    graphs_dir: Path,
) -> list[dict[str, Any]]:
    """Generate Graphs 10–12 from simulated appliance operations and building totals."""
    apply_academic_style()
    apps_master = pd.read_parquet(appliances_master_path).copy()
    ops = pd.read_parquet(appliance_ops_path).copy()
    hbld = pd.read_parquet(hourly_building_path).copy()

    ops["date_dt"] = pd.to_datetime(ops["Date"])
    min_d, max_d = ops["date_dt"].min(), ops["date_dt"].max()
    n_days_total = max(1, int((max_d - min_d).days) + 1)
    hbld["ts"] = pd.to_datetime(hbld["timestamp_start"])
    hbld_win = hbld[(hbld["ts"] >= min_d) & (hbld["ts"] < max_d + pd.Timedelta(days=1))].copy()
    total_bld_kwh = float(hbld_win["total_energy_kwh"].sum())

    findings: list[dict[str, Any]] = []

    # ── Graph 10: Appliance-Wise Electricity Consumption (All Categories) ──────
    ops_by_app = ops.groupby(["Appliance_Name", "Is_Flexible"], as_index=False)[
        "Energy_Consumed_kWh"
    ].sum()
    nonflex_master = apps_master[~apps_master["Is_Flexible"]].copy()
    nonflex_master["Energy_Consumed_kWh"] = (
        nonflex_master["Typical_Daily_Energy_kWh"].astype(float) * n_days_total
    )
    nonflex_by_app = nonflex_master.groupby(["Appliance_Name", "Is_Flexible"], as_index=False)[
        "Energy_Consumed_kWh"
    ].sum()
    by_app = (
        pd.concat([ops_by_app, nonflex_by_app], ignore_index=True)
        .groupby(["Appliance_Name", "Is_Flexible"], as_index=False)["Energy_Consumed_kWh"]
        .sum()
        .sort_values("Energy_Consumed_kWh", ascending=True)
    )
    bar_colors = [
        COLORS["secondary_green"] if bool(flx) else COLORS["primary_blue"]
        for flx in by_app["Is_Flexible"]
    ]

    fig, ax = plt.subplots(figsize=(10, 5.6))
    bars = ax.barh(by_app["Appliance_Name"], by_app["Energy_Consumed_kWh"], color=bar_colors)
    max_e = float(by_app["Energy_Consumed_kWh"].max())
    for bar, (_, row) in zip(bars, by_app.iterrows(), strict=True):
        tag = "Flexible" if bool(row["Is_Flexible"]) else "Essential"
        ax.text(
            bar.get_width() + max_e * 0.015,
            bar.get_y() + bar.get_height() / 2,
            f"{row['Energy_Consumed_kWh']:,.0f} kWh ({tag})",
            va="center",
            fontsize=8.8,
            color=COLORS["dark_text"],
        )
    ax.set_xlabel("Simulated Operating Energy (kWh)")
    ax.set_ylabel("Appliance Category")
    ax.set_xlim(0, max_e * 1.28)
    ax.set_title(
        f"Graph 10 — Appliance-Wise Electricity Consumption ({min_d.strftime('%Y-%m-%d')} to {max_d.strftime('%Y-%m-%d')})"
    )
    ax.grid(axis="x")
    g10_path = save_figure(fig, graphs_dir / "10_appliance_consumption.png")

    top_app = by_app.iloc[-1]
    findings.append(
        make_finding(
            graph_id=10,
            slug="10_appliance_consumption",
            title="Appliance-Wise Electricity Consumption",
            question="Which electrical appliance categories consume the most electricity across the 200 flats?",
            purpose="Rank simulated appliance energy consumption and separate flexible vs essential categories.",
            columns_used=[
                "appliance_consumption[Appliance_Name, Energy_Consumed_kWh, Is_Flexible]"
            ],
            graph_path=g10_path,
            metrics={
                "appliance_categories_count": int(len(by_app)),
                "top_consumer": str(top_app["Appliance_Name"]),
                "top_consumer_kwh": round(float(top_app["Energy_Consumed_kWh"]), 2),
                "ops_date_window": f"{min_d.strftime('%Y-%m-%d')} to {max_d.strftime('%Y-%m-%d')}",
            },
            interpretation=(
                f"{top_app['Appliance_Name']} consumes the most electricity "
                f"({top_app['Energy_Consumed_kWh']:,.1f} kWh) across the 200 flats, followed by major "
                "high-wattage flexible loads (Water Heater / Geyser, EV Charger, Washing Machine, Dishwasher)."
            ),
            relevance=(
                "Separating essential comfort/baseline appliances (Refrigerator, AC, Lighting, Fans) "
                "from flexible loads guarantees resident comfort while targeting high-kW shiftable devices."
            ),
            conclusion=(
                "High-power flexible appliances represent substantial energy volume suitable for time-shifting."
            ),
        )
    )

    # ── Graph 11: Flexible vs Non-Flexible Electricity Consumption (Donut) ───
    flex_kwh = float(ops[ops["Is_Flexible"]]["Energy_Consumed_kWh"].sum())
    nonflex_ops_kwh = float(nonflex_by_app["Energy_Consumed_kWh"].sum())
    # Reconcile total building energy over identical date window
    residual_bg_kwh = max(0.0, total_bld_kwh - flex_kwh - nonflex_ops_kwh)
    nonflex_total_kwh = nonflex_ops_kwh + residual_bg_kwh
    denom = max(1e-6, flex_kwh + nonflex_total_kwh)
    flex_pct = flex_kwh / denom * 100.0
    nonflex_pct = nonflex_total_kwh / denom * 100.0

    fig, ax = plt.subplots(figsize=(8.2, 5.4))
    wedges, _ = ax.pie(
        [flex_kwh, nonflex_total_kwh],
        colors=[COLORS["secondary_green"], COLORS["primary_blue"]],
        startangle=90,
        wedgeprops={"width": 0.42, "edgecolor": "white", "linewidth": 2},
    )
    ax.text(
        0,
        0,
        f"Total Building\n{denom:,.0f} kWh",
        ha="center",
        va="center",
        fontsize=11.5,
        fontweight="bold",
        color=COLORS["dark_text"],
    )
    ax.legend(
        wedges,
        [
            f"Flexible Appliances: {flex_kwh:,.0f} kWh ({flex_pct:.1f}%)",
            f"Non-Flexible & Residual Background: {nonflex_total_kwh:,.0f} kWh ({nonflex_pct:.1f}%)",
        ],
        loc="lower center",
        bbox_to_anchor=(0.5, -0.14),
    )
    ax.set_title("Graph 11 — Flexible vs Non-Flexible & Background Building Energy Share")
    g11_path = save_figure(fig, graphs_dir / "11_flexible_energy.png")

    findings.append(
        make_finding(
            graph_id=11,
            slug="11_flexible_energy",
            title="Flexible vs Non-Flexible Electricity Consumption",
            question="How much electricity consumption is potentially available for load shifting?",
            purpose="Reconcile flexible appliance energy against non-flexible and background building demand.",
            columns_used=[
                "appliance_consumption[Energy_Consumed_kWh, Is_Flexible]",
                "hourly_building_consumption[total_energy_kwh]",
            ],
            graph_path=g11_path,
            metrics={
                "window_total_building_kwh": round(denom, 2),
                "flexible_energy_kwh": round(flex_kwh, 2),
                "flexible_share_pct": round(flex_pct, 2),
                "nonflexible_and_background_kwh": round(nonflex_total_kwh, 2),
                "nonflexible_share_pct": round(nonflex_pct, 2),
            },
            interpretation=(
                f"Over the simulated operation window ({denom:,.0f} kWh total), eligible flexible appliances "
                f"account for {flex_kwh:,.0f} kWh ({flex_pct:.1f}%), while non-flexible essential appliances "
                f"and background base load represent {nonflex_total_kwh:,.0f} kWh ({nonflex_pct:.1f}%)."
            ),
            relevance=(
                "Explains why MILP optimization acts strictly on the shiftable slice while preserving "
                "all non-flexible demand and 100% of required device energy."
            ),
            conclusion=(
                f"With {flex_pct:.1f}% potentially flexible energy, coordinated scheduling can meaningfully lower "
                "peak demand without altering total daily energy consumption."
            ),
        )
    )

    # ── Graph 12: Flexible Appliance Contribution During Peak Hours ──────────
    flex_ops = ops[ops["Is_Flexible"]].copy()
    flex_ops["start_ts"] = pd.to_datetime(flex_ops["Original_Start_Timestamp"])
    flex_ops["start_h"] = flex_ops["start_ts"].dt.hour
    flex_ops["dur_h"] = np.maximum(
        1, np.rint(flex_ops["Operating_Duration_Hours"].astype(float)).astype(int)
    )
    n_days = max(1, int(flex_ops["Date"].nunique()))

    flex_cats = ["Washing Machine", "Water Heater", "EV Charger", "Dishwasher"]
    hourly_cat = np.zeros((24, len(flex_cats) + 1), dtype=np.float64)
    cat_idx_map = {c: i for i, c in enumerate(flex_cats)}

    for row in flex_ops.itertuples(index=False):
        c_idx = cat_idx_map.get(str(row.Appliance_Name), len(flex_cats))
        pw = float(row.Average_Operating_Power_kW)
        sh = int(row.start_h)
        for d in range(int(row.dur_h)):
            hourly_cat[(sh + d) % 24, c_idx] += pw / n_days

    hours = np.arange(24)
    fig, ax = plt.subplots(figsize=(11, 5.0))
    ax.axvspan(
        17.5, 22.5, color="#FEF3C7", alpha=0.65, label="Building Evening Peak Window (18:00–22:00)"
    )

    stack_colors = [
        COLORS["primary_blue"],
        COLORS["peak_orange"],
        COLORS["secondary_green"],
        "#0284C7",
        COLORS["neutral_slate"],
    ]
    labels = [
        "Washing Machine",
        "Water Heater (Geyser)",
        "EV Charger",
        "Dishwasher",
        "Other Flexible",
    ]
    bottom = np.zeros(24, dtype=np.float64)
    for col_i in range(len(labels)):
        vals_col = hourly_cat[:, col_i]
        if vals_col.sum() <= 0 and col_i == 4:
            continue
        ax.bar(
            hours,
            vals_col,
            bottom=bottom,
            color=stack_colors[col_i],
            label=labels[col_i],
            width=0.72,
        )
        bottom += vals_col

    pk_flex_h = int(np.argmax(bottom))
    pk_flex_kw = float(bottom[pk_flex_h])
    evening_avg_kw = float(np.mean(bottom[18:23]))
    offpeak_avg_kw = float(np.mean(bottom[0:6]))

    ax.set_xticks(hours)
    ax.set_xlabel("Hour of Day (00–23)")
    ax.set_ylabel("Average Flexible Demand Across 200 Flats (kW)")
    ax.set_title("Graph 12 — Hourly Flexible Appliance Demand During Building Peak Hours")
    ax.grid(axis="y")
    ax.legend(loc="upper left", ncol=2)
    g12_path = save_figure(fig, graphs_dir / "12_flexible_peak_contribution.png")

    findings.append(
        make_finding(
            graph_id=12,
            slug="12_flexible_peak_contribution",
            title="Flexible Appliance Contribution During Peak Hours",
            question="Which flexible appliances operate during high electricity demand periods?",
            purpose="Pinpoint which shiftable appliances coincide with evening building peaks.",
            columns_used=[
                "appliance_consumption[Appliance_Name, Original_Start_Timestamp, Operating_Duration_Hours, Average_Operating_Power_kW]"
            ],
            graph_path=g12_path,
            metrics={
                "flexible_peak_hour": f"{pk_flex_h:02d}:00",
                "flexible_peak_kw": round(pk_flex_kw, 2),
                "evening_18_22_mean_flex_kw": round(evening_avg_kw, 2),
                "overnight_00_05_mean_flex_kw": round(offpeak_avg_kw, 2),
            },
            interpretation=(
                f"Flexible appliance load peaks at {pk_flex_kw:.2f} kW around {pk_flex_h:02d}:00 "
                f"and averages {evening_avg_kw:.2f} kW during evening peak hours (18:00–22:00), "
                f"compared with only {offpeak_avg_kw:.2f} kW overnight (00:00–05:00)."
            ),
            relevance=(
                "Directly justifies GridSmart's MILP formulation: shifting EV chargers, washing machines, "
                "water heaters, and dishwashers out of 18:00–22:00 cuts coincident peak demand."
            ),
            conclusion=(
                "Flexible appliances heavily overlap with evening peak hours, confirming strong MILP peak-shaving potential."
            ),
        )
    )

    return findings
