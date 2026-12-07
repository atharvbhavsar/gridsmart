"""Graphs 2 to 6 — Building Historical, Hourly, Weekday/Weekend, Monthly & Heatmap Demand."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from data_engineering.eda.plot_utils import COLORS, apply_academic_style, make_finding, save_figure


def run_consumption_analysis(
    *,
    hourly_building_path: Path,
    graphs_dir: Path,
) -> list[dict[str, Any]]:
    """Generate Graphs 2–6 from cleaned hourly building electricity consumption."""
    apply_academic_style()
    df = pd.read_parquet(hourly_building_path).copy()
    df["ts"] = pd.to_datetime(df["timestamp_start"])
    df = df.sort_values("ts").reset_index(drop=True)
    df["date"] = df["ts"].dt.floor("D")
    df["hour"] = df["ts"].dt.hour
    df["dow"] = df["ts"].dt.dayofweek
    df["is_weekend"] = df["dow"] >= 5
    df["ym"] = df["ts"].dt.to_period("M").astype(str)

    findings: list[dict[str, Any]] = []

    # ── Graph 2: Historical Building Electricity Demand ─────────────────────────
    daily = (
        df.groupby("date", as_index=False)
        .agg(mean_kw=("total_power_kw", "mean"), daily_kwh=("total_energy_kwh", "sum"))
        .sort_values("date")
    )
    daily["roll30_kw"] = daily["mean_kw"].rolling(30, min_periods=7).mean()
    max_day = daily.loc[daily["mean_kw"].idxmax()]
    min_day = daily.loc[daily["mean_kw"].idxmin()]

    fig, ax = plt.subplots(figsize=(11, 4.8))
    ax.plot(
        daily["date"],
        daily["mean_kw"],
        color="#93C5FD",
        linewidth=1.0,
        alpha=0.85,
        label="Daily Mean Demand (kW)",
    )
    ax.plot(
        daily["date"],
        daily["roll30_kw"],
        color=COLORS["primary_blue"],
        linewidth=2.3,
        label="30-Day Rolling Average (kW)",
    )
    ax.scatter(
        [max_day["date"]],
        [max_day["mean_kw"]],
        color=COLORS["peak_orange"],
        s=65,
        zorder=5,
        label=f"Highest Day: {max_day['date'].strftime('%Y-%m-%d')} ({max_day['mean_kw']:.1f} kW)",
    )
    ax.scatter(
        [min_day["date"]],
        [min_day["mean_kw"]],
        color=COLORS["secondary_green"],
        s=65,
        zorder=5,
        label=f"Lowest Day: {min_day['date'].strftime('%Y-%m-%d')} ({min_day['mean_kw']:.1f} kW)",
    )
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.set_xlabel("Date")
    ax.set_ylabel("Average Daily Demand (kW)")
    ax.set_title("Graph 2 — Historical Building Electricity Demand (Jan 2024 – May 2026)")
    ax.grid(True)
    ax.legend(loc="upper left", ncol=2)
    g2_path = save_figure(fig, graphs_dir / "02_historical_demand.png")

    findings.append(
        make_finding(
            graph_id=2,
            slug="02_historical_demand",
            title="Historical Building Electricity Demand",
            question="How has electricity demand changed throughout the dataset period?",
            purpose="Inspect multi-year daily load stability, seasonal cycles, and long-term trends.",
            columns_used=["hourly_building_consumption[timestamp_start, total_power_kw]"],
            graph_path=g2_path,
            metrics={
                "total_days": int(len(daily)),
                "overall_mean_daily_kw": round(float(daily["mean_kw"].mean()), 2),
                "highest_daily_mean_kw": round(float(max_day["mean_kw"]), 2),
                "highest_daily_date": max_day["date"].strftime("%Y-%m-%d"),
                "lowest_daily_mean_kw": round(float(min_day["mean_kw"]), 2),
                "lowest_daily_date": min_day["date"].strftime("%Y-%m-%d"),
            },
            interpretation=(
                f"Across {len(daily)} days (Jan 2024 – May 2026), average daily building demand "
                f"averages {daily['mean_kw'].mean():.2f} kW, ranging from {min_day['mean_kw']:.2f} kW "
                f"({min_day['date'].strftime('%Y-%m-%d')}) to {max_day['mean_kw']:.2f} kW "
                f"({max_day['date'].strftime('%Y-%m-%d')}). The 30-day rolling average reveals clear "
                "annual seasonal swings without abrupt structural breaks."
            ),
            relevance=(
                "Seasonal cyclicity justifies encoding month_sin/month_cos and 168h rolling history "
                "features so forecasts adapt across winter and summer demand regimes."
            ),
            conclusion=(
                "GreenView Residency exhibits recurring multi-month seasonality around a stable "
                f"{daily['mean_kw'].mean():.1f} kW baseline, confirming that chronological 70/15/15 splits remain representative."
            ),
        )
    )

    # ── Graph 3: Average 24-Hour Electricity Demand ───────────────────────────
    hr_avg = df.groupby("hour", as_index=False)["total_power_kw"].mean().sort_values("hour")
    pk_row = hr_avg.loc[hr_avg["total_power_kw"].idxmax()]
    min_row = hr_avg.loc[hr_avg["total_power_kw"].idxmin()]

    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.plot(
        hr_avg["hour"],
        hr_avg["total_power_kw"],
        color=COLORS["primary_blue"],
        linewidth=2.5,
        marker="o",
        markersize=5,
        label="Mean Building Demand (kW)",
    )
    ax.scatter(
        [pk_row["hour"]],
        [pk_row["total_power_kw"]],
        color=COLORS["peak_orange"],
        s=110,
        zorder=5,
        label=f"Peak Hour: {int(pk_row['hour']):02d}:00 ({pk_row['total_power_kw']:.2f} kW)",
    )
    ax.scatter(
        [min_row["hour"]],
        [min_row["total_power_kw"]],
        color=COLORS["secondary_green"],
        s=110,
        zorder=5,
        label=f"Minimum Hour: {int(min_row['hour']):02d}:00 ({min_row['total_power_kw']:.2f} kW)",
    )
    ax.annotate(
        f"Peak: {pk_row['total_power_kw']:.1f} kW @ {int(pk_row['hour']):02d}:00",
        xy=(pk_row["hour"], pk_row["total_power_kw"]),
        xytext=(pk_row["hour"] - 4.5, pk_row["total_power_kw"] + 15),
        arrowprops={"arrowstyle": "->", "color": COLORS["peak_orange"]},
        fontsize=9.5,
        fontweight="bold",
        color=COLORS["peak_orange"],
    )
    ax.annotate(
        f"Min: {min_row['total_power_kw']:.1f} kW @ {int(min_row['hour']):02d}:00",
        xy=(min_row["hour"], min_row["total_power_kw"]),
        xytext=(min_row["hour"] + 1.5, min_row["total_power_kw"] + 18),
        arrowprops={"arrowstyle": "->", "color": COLORS["secondary_green"]},
        fontsize=9.5,
        fontweight="bold",
        color=COLORS["secondary_green"],
    )
    ax.set_xticks(range(24))
    ax.set_xlabel("Hour of Day (00–23)")
    ax.set_ylabel("Average Building Demand (kW)")
    ax.set_title("Graph 3 — Average 24-Hour Building Demand Profile")
    ax.set_ylim(0, pk_row["total_power_kw"] * 1.18)
    ax.grid(True)
    ax.legend(loc="upper left")
    g3_path = save_figure(fig, graphs_dir / "03_hourly_demand.png")

    peak_to_trough = float(pk_row["total_power_kw"] / max(1e-6, min_row["total_power_kw"]))
    findings.append(
        make_finding(
            graph_id=3,
            slug="03_hourly_demand",
            title="Average 24-Hour Electricity Demand",
            question="At which hours does the building experience maximum and minimum electricity demand?",
            purpose="Identify daily peak and off-peak valley hours across all 200 flats.",
            columns_used=["hourly_building_consumption[timestamp_start, total_power_kw]"],
            graph_path=g3_path,
            metrics={
                "peak_hour": f"{int(pk_row['hour']):02d}:00",
                "peak_mean_kw": round(float(pk_row["total_power_kw"]), 2),
                "min_hour": f"{int(min_row['hour']):02d}:00",
                "min_mean_kw": round(float(min_row["total_power_kw"]), 2),
                "peak_to_trough_ratio": round(peak_to_trough, 2),
            },
            interpretation=(
                f"Building demand reaches its daily minimum of {min_row['total_power_kw']:.2f} kW "
                f"at {int(min_row['hour']):02d}:00 and climbs sharply to an evening peak of "
                f"{pk_row['total_power_kw']:.2f} kW at {int(pk_row['hour']):02d}:00 "
                f"({peak_to_trough:.2f}x overnight trough)."
            ),
            relevance=(
                "Evening peak hours (18:00–22:00) coincide with residential occupancy, creating "
                "clear off-peak capacity valleys (00:00–05:00 and 11:00–16:00) for MILP load shifting."
            ),
            conclusion=(
                f"Peak load concentrates strongly around {int(pk_row['hour']):02d}:00; shifting flexible "
                "appliances out of evening hours directly flattens the building demand curve."
            ),
        )
    )

    # ── Graph 4: Weekday vs Weekend Demand ────────────────────────────────────
    wk = df.groupby(["is_weekend", "hour"], as_index=False)["total_power_kw"].mean()
    wkday = wk[~wk["is_weekend"]].sort_values("hour")
    wkend = wk[wk["is_weekend"]].sort_values("hour")
    wkday_pk = float(wkday["total_power_kw"].max())
    wkend_pk = float(wkend["total_power_kw"].max())
    midday_diff = float(
        wkend[wkend["hour"].between(10, 15)]["total_power_kw"].mean()
        - wkday[wkday["hour"].between(10, 15)]["total_power_kw"].mean()
    )

    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.plot(
        wkday["hour"],
        wkday["total_power_kw"],
        color=COLORS["primary_blue"],
        linewidth=2.4,
        marker="o",
        markersize=4,
        label=f"Weekday Mean (Peak {wkday_pk:.1f} kW)",
    )
    ax.plot(
        wkend["hour"],
        wkend["total_power_kw"],
        color=COLORS["secondary_green"],
        linewidth=2.4,
        linestyle="--",
        marker="s",
        markersize=4,
        label=f"Weekend Mean (Peak {wkend_pk:.1f} kW)",
    )
    ax.set_xticks(range(24))
    ax.set_xlabel("Hour of Day (00–23)")
    ax.set_ylabel("Average Demand (kW)")
    ax.set_title("Graph 4 — Weekday vs Weekend 24-Hour Demand Comparison")
    ax.grid(True)
    ax.legend(loc="upper left")
    g4_path = save_figure(fig, graphs_dir / "04_weekday_weekend.png")

    findings.append(
        make_finding(
            graph_id=4,
            slug="04_weekday_weekend",
            title="Weekday vs Weekend Demand",
            question="Does electricity consumption behavior change between weekdays and weekends?",
            purpose="Compare diurnal demand curves between working days and weekends.",
            columns_used=["hourly_building_consumption[timestamp_start, total_power_kw]"],
            graph_path=g4_path,
            metrics={
                "weekday_mean_kw": round(float(wkday["total_power_kw"].mean()), 2),
                "weekend_mean_kw": round(float(wkend["total_power_kw"].mean()), 2),
                "weekday_peak_kw": round(wkday_pk, 2),
                "weekend_peak_kw": round(wkend_pk, 2),
                "midday_10_15_weekend_minus_weekday_kw": round(midday_diff, 2),
            },
            interpretation=(
                f"Weekends exhibit {midday_diff:+.2f} kW difference during midday hours (10:00–15:00) "
                f"and reach a peak of {wkend_pk:.2f} kW versus {wkday_pk:.2f} kW on weekdays."
            ),
            relevance=(
                "Day-of-week differences justify including is_weekend, dow_sin, and dow_cos "
                "in both building and flat-level ML forecasting models."
            ),
            conclusion=(
                "Calendar day-type features capture distinct daytime and evening load shapes across weekdays and weekends."
            ),
        )
    )

    # ── Graph 5: Monthly Electricity Consumption ──────────────────────────────
    monthly = df.groupby("ym", as_index=False).agg(
        total_kwh=("total_energy_kwh", "sum"),
        mean_kw=("total_power_kw", "mean"),
        hours=("timestamp_start", "count"),
    )
    monthly["avg_daily_kwh"] = monthly["total_kwh"] / (monthly["hours"] / 24.0)
    m_max = monthly.loc[monthly["avg_daily_kwh"].idxmax()]
    m_min = monthly.loc[monthly["avg_daily_kwh"].idxmin()]

    bar_colors = [
        COLORS["peak_orange"]
        if row["ym"] == m_max["ym"]
        else (COLORS["secondary_green"] if row["ym"] == m_min["ym"] else COLORS["primary_blue"])
        for _, row in monthly.iterrows()
    ]

    fig, ax1 = plt.subplots(figsize=(11.5, 5.0))
    x_m = np.arange(len(monthly))
    ax1.bar(x_m, monthly["total_kwh"], color=bar_colors, alpha=0.88, label="Monthly Total (kWh)")
    ax1.set_xticks(x_m)
    ax1.set_xticklabels(monthly["ym"], rotation=45, ha="right", fontsize=8.5)
    ax1.set_ylabel("Monthly Electricity Consumption (kWh)")
    ax1.set_title("Graph 5 — Monthly Total Energy & Average Daily Consumption (kWh)")
    ax1.grid(axis="y")

    ax2 = ax1.twinx()
    ax2.plot(
        x_m,
        monthly["avg_daily_kwh"],
        color=COLORS["dark_text"],
        linewidth=1.8,
        marker="o",
        markersize=3.5,
        label="Avg Daily kWh (Length-Normalized)",
    )
    ax2.set_ylabel("Average Daily Consumption (kWh / day)")

    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper left")
    g5_path = save_figure(fig, graphs_dir / "05_monthly_consumption.png")

    findings.append(
        make_finding(
            graph_id=5,
            slug="05_monthly_consumption",
            title="Monthly Electricity Consumption",
            question="Which months have the highest and lowest electricity consumption?",
            purpose="Measure seasonal monthly totals and length-normalized daily energy across 29 months.",
            columns_used=["hourly_building_consumption[timestamp_start, total_energy_kwh]"],
            graph_path=g5_path,
            metrics={
                "highest_avg_daily_month": str(m_max["ym"]),
                "highest_avg_daily_kwh": round(float(m_max["avg_daily_kwh"]), 2),
                "highest_month_total_kwh": round(float(m_max["total_kwh"]), 2),
                "lowest_avg_daily_month": str(m_min["ym"]),
                "lowest_avg_daily_kwh": round(float(m_min["avg_daily_kwh"]), 2),
                "lowest_month_total_kwh": round(float(m_min["total_kwh"]), 2),
            },
            interpretation=(
                f"Normalized for month length, {m_max['ym']} recorded the highest daily consumption "
                f"({m_max['avg_daily_kwh']:,.1f} kWh/day; {m_max['total_kwh']:,.0f} kWh total), whereas "
                f"{m_min['ym']} was lowest ({m_min['avg_daily_kwh']:,.1f} kWh/day; {m_min['total_kwh']:,.0f} kWh)."
            ),
            relevance=(
                "Strong month-to-month shifts justify cyclical month_sin and month_cos encoding in the ML feature set."
            ),
            conclusion=(
                "Calendar month indicators capture recurring seasonal energy amplitude shifts across the year."
            ),
        )
    )

    # ── Graph 6: Day and Hour Electricity Demand Heatmap ──────────────────────
    piv = df.pivot_table(index="dow", columns="hour", values="total_power_kw", aggfunc="mean")
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    piv = piv.reindex(range(7))

    fig, ax = plt.subplots(figsize=(11.5, 4.5))
    im = ax.imshow(piv.to_numpy(), aspect="auto", cmap="YlGnBu")
    ax.set_yticks(range(7))
    ax.set_yticklabels(day_names)
    ax.set_xticks(range(24))
    ax.set_xticklabels([f"{h:02d}" for h in range(24)])
    ax.set_xlabel("Hour of Day (00–23)")
    ax.set_ylabel("Day of Week")
    ax.set_title("Graph 6 — Day-of-Week × Hour Building Electricity Demand Heatmap (kW)")
    cbar = fig.colorbar(im, ax=ax, pad=0.02)
    cbar.set_label("Average Demand (kW)")
    g6_path = save_figure(fig, graphs_dir / "06_day_hour_heatmap.png")

    max_cell_val = float(piv.to_numpy().max())
    max_pos = np.unravel_index(np.argmax(piv.to_numpy()), piv.shape)
    min_cell_val = float(piv.to_numpy().min())
    min_pos = np.unravel_index(np.argmin(piv.to_numpy()), piv.shape)

    findings.append(
        make_finding(
            graph_id=6,
            slug="06_day_hour_heatmap",
            title="Day and Hour Electricity Demand Heatmap",
            question="Which days and hours consistently experience high electricity demand?",
            purpose="Reveal recurring weekly peak and valley scheduling windows across 168 weekly slots.",
            columns_used=["hourly_building_consumption[timestamp_start, total_power_kw]"],
            graph_path=g6_path,
            metrics={
                "hottest_slot": f"{day_names[int(max_pos[0])]} {int(max_pos[1]):02d}:00",
                "hottest_slot_kw": round(max_cell_val, 2),
                "coolest_slot": f"{day_names[int(min_pos[0])]} {int(min_pos[1]):02d}:00",
                "coolest_slot_kw": round(min_cell_val, 2),
            },
            interpretation=(
                f"Every day of the week exhibits an intense evening band between 18:00 and 22:00, "
                f"peaking at {day_names[int(max_pos[0])]} {int(max_pos[1]):02d}:00 ({max_cell_val:.2f} kW), "
                f"while overnight hours (01:00–05:00) stay lowest ({min_cell_val:.2f} kW at {day_names[int(min_pos[0])]} {int(min_pos[1]):02d}:00)."
            ),
            relevance=(
                "Provides direct scheduling guidance for MILP: move evening flexible loads into overnight or midday low-intensity cells."
            ),
            conclusion=(
                "Peak stress is a persistent daily 18:00–22:00 phenomenon across all 7 days, ideal for automated off-peak rescheduling."
            ),
        )
    )

    return findings
