"""Visualization generation for Module 03 exploratory data analysis."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from gridsmart.logging import get_logger
from gridsmart.profiling.analyzer import ProfilingBundle

logger = get_logger(__name__)


def generate_all_figures(
    df: pd.DataFrame,
    bundle: ProfilingBundle,
    figures_dir: Path,
) -> list[Path]:
    """Generate and save all Module 03 exploratory and data-quality visualizations."""
    figures_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"figure.dpi": 140, "axes.grid": True, "grid.alpha": 0.25})

    saved: list[Path] = [
        _plot_historical_demand(bundle, figures_dir / "01_historical_demand.png"),
        _plot_hourly_distribution(bundle, figures_dir / "02_hourly_demand_distribution.png"),
        _plot_day_of_week(bundle, figures_dir / "03_day_of_week_patterns.png"),
        _plot_missing_and_zeros(bundle, figures_dir / "04_missing_and_zero_heatmap.png"),
        _plot_customer_completeness(bundle, figures_dir / "05_customer_completeness_ranking.png"),
        _plot_unusual_readings(df, bundle, figures_dir / "06_unusual_readings_boxplots.png"),
        _plot_seasonal_patterns(bundle, figures_dir / "07_seasonal_consumption_patterns.png"),
    ]
    logger.info(
        "Generated profiling visualizations",
        extra={"figures_dir": str(figures_dir), "count": len(saved)},
    )
    return saved


def _plot_historical_demand(bundle: ProfilingBundle, out_path: Path) -> Path:
    daily = bundle.daily_total_stats
    fig, ax = plt.subplots(figsize=(12, 4.8))
    if not daily.empty:
        ax.plot(daily.index, daily["mean"] / 1000.0, label="Daily Mean Total Load (MW)", lw=1.1)
        ax.plot(
            daily.index,
            daily["max"] / 1000.0,
            label="Daily Peak Total Load (MW)",
            lw=0.9,
            alpha=0.65,
        )
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.set_title(
        f"Historical Aggregate Electricity Demand ({bundle.overview.customer_count} Clients)"
    )
    ax.set_xlabel("Date")
    ax.set_ylabel("Total Power (MW = 1,000 kW)")
    ax.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return out_path


def _plot_hourly_distribution(bundle: ProfilingBundle, out_path: Path) -> Path:
    tp = bundle.temporal_patterns
    hours = list(range(24))
    keys = [f"{h:02d}" for h in hours]
    mean_v = [tp.hourly_mean_kw.get(k, 0.0) / 1000.0 for k in keys]
    med_v = [tp.hourly_median_kw.get(k, 0.0) / 1000.0 for k in keys]
    p05_v = [tp.hourly_p05_kw.get(k, 0.0) / 1000.0 for k in keys]
    p95_v = [tp.hourly_p95_kw.get(k, 0.0) / 1000.0 for k in keys]

    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.fill_between(hours, p05_v, p95_v, alpha=0.22, label="P05-P95 Band")
    ax.plot(hours, mean_v, marker="o", ms=4, lw=2.0, label="Mean Total Load (MW)")
    ax.plot(hours, med_v, linestyle="--", lw=1.6, label="Median Total Load (MW)")
    ax.set_xticks(hours)
    ax.set_title("Hourly Demand Distribution Across 24 Hours")
    ax.set_xlabel("Hour of Day (Europe/Lisbon)")
    ax.set_ylabel("Total Power (MW)")
    ax.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return out_path


def _plot_day_of_week(bundle: ProfilingBundle, out_path: Path) -> Path:
    tp = bundle.temporal_patterns
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    means = [tp.day_of_week_mean_kw.get(d, 0.0) / 1000.0 for d in days]
    maxs = [tp.day_of_week_max_kw.get(d, 0.0) / 1000.0 for d in days]

    x = np.arange(len(days))
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.bar(x, means, width=0.55, color="#2b6cb0", label="Mean Load (MW)")
    ax.plot(x, maxs, color="#c53030", marker="D", lw=1.5, label="Max Load (MW)")
    ax.set_xticks(x, [d[:3] for d in days])
    ax.set_title("Day-of-Week Electricity Demand Patterns")
    ax.set_xlabel("Day of Week")
    ax.set_ylabel("Total Power (MW)")
    ax.legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return out_path


def _plot_missing_and_zeros(bundle: ProfilingBundle, out_path: Path) -> Path:
    ov = bundle.overview
    cp = bundle.customer_profile

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.0), gridspec_kw={"width_ratios": [1, 1.8]})

    labels = [
        "Missing\n(NaN)",
        "Negative\nValues",
        "Infinite\nValues",
        "Missing\nTimestamps",
        "Zero\nReadings",
    ]
    counts = [
        ov.missing_value_count,
        ov.negative_reading_count,
        ov.infinite_value_count,
        ov.missing_timestamp_count,
        ov.zero_reading_count,
    ]
    bars = ax1.bar(labels, counts, color=["#718096", "#e53e3e", "#dd6b20", "#805ad5", "#3182ce"])
    ax1.set_title("Data Quality Anomalies vs Zero Readings")
    ax1.set_ylabel("Count")
    for bar, val in zip(bars, counts, strict=True):
        ax1.text(
            bar.get_x() + bar.get_width() / 2.0,
            bar.get_height(),
            f"{val:,}",
            ha="center",
            va="bottom",
            fontsize=8,
        )

    mzero = bundle.monthly_zero_fraction
    if not mzero.empty and not cp.empty:
        ordered_cids = cp.sort_values(["first_nonzero_timestamp", "customer_id"])[
            "customer_id"
        ].tolist()
        ordered_cids = [c for c in ordered_cids if c in mzero.columns]
        mat = mzero[ordered_cids].to_numpy().T * 100.0
        im = ax2.imshow(
            mat, aspect="auto", cmap="YlOrRd", vmin=0, vmax=100, interpolation="nearest"
        )
        n_months = mzero.shape[0]
        tick_step = max(1, n_months // 8)
        tick_pos = list(range(0, n_months, tick_step))
        tick_lbl = [mzero.index[i].strftime("%Y-%m") for i in tick_pos]
        ax2.set_xticks(tick_pos, tick_lbl, rotation=30, ha="right", fontsize=8)
        ax2.set_title("Monthly Zero-Reading % by Customer (Sorted by Activation)")
        ax2.set_xlabel("Month")
        ax2.set_ylabel("Customer Index (Sorted)")
        fig.colorbar(im, ax=ax2, label="Zero Readings (%)")
    else:
        ax2.set_title("Monthly Zero-Reading % Heatmap")

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return out_path


def _plot_customer_completeness(bundle: ProfilingBundle, out_path: Path) -> Path:
    cp = bundle.customer_profile.copy()
    fig, ax = plt.subplots(figsize=(11, 4.8))
    if not cp.empty:
        cp["active_completeness_pct"] = 100.0 - cp["active_zero_pct"]
        cp_sorted = cp.sort_values(
            ["selected_for_community", "active_completeness_pct"], ascending=[False, False]
        ).reset_index(drop=True)
        colors = np.where(cp_sorted["selected_for_community"], "#2f855a", "#e53e3e")
        ax.bar(
            np.arange(len(cp_sorted)),
            cp_sorted["active_completeness_pct"],
            color=colors,
            width=1.0,
        )
        selected_n = int(cp_sorted["selected_for_community"].sum())
        rejected_n = len(cp_sorted) - selected_n
        ax.set_title(
            f"Customer Active-Span Non-Zero Completeness Ranking "
            f"(Selected={selected_n}, Excluded={rejected_n})"
        )
    else:
        ax.set_title("Customer Completeness Ranking")

    ax.set_xlabel("Customers (Ranked)")
    ax.set_ylabel("Active-Span Non-Zero Completeness (%)")
    ax.set_ylim(0, 105)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return out_path


def _plot_unusual_readings(df: pd.DataFrame, bundle: ProfilingBundle, out_path: Path) -> Path:
    cp = bundle.customer_profile
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.0))

    if not cp.empty and not df.empty:
        active_cp = cp[cp["mean_kw"] > 0].sort_values("extreme_high_iqr_count", ascending=False)
        top_cids = active_cp["customer_id"].head(8).tolist()
        if top_cids:
            series_list = []
            for cid in top_cids:
                mean_val = float(active_cp.loc[active_cp["customer_id"] == cid, "mean_kw"].iloc[0])
                vals = df[cid].to_numpy(dtype=np.float64)
                vals = vals[np.isfinite(vals)]
                series_list.append(vals / mean_val if mean_val > 0 else vals)
            ax1.boxplot(series_list, tick_labels=top_cids, showfliers=True)
            ax1.tick_params(axis="x", rotation=25)
    ax1.set_title("Normalized Load Boxplots (Top Extreme-IQR Customers)")
    ax1.set_xlabel("Customer ID")
    ax1.set_ylabel("Load Ratio (kW / Customer Mean)")

    oct_df = bundle.october_dst_comparison
    if not oct_df.empty:
        windows = ["00:00-00:45", "01:00-01:45 (DST)", "02:00-02:45"]
        groups = [
            oct_df.loc[oct_df["window"] == w, "total_kw"].to_numpy() / 1000.0 for w in windows
        ]
        groups = [g for g in groups if len(g) > 0]
        valid_labels = [w for w in windows if not oct_df.loc[oct_df["window"] == w].empty]
        if groups:
            ax2.boxplot(groups, tick_labels=valid_labels)
    ax2.set_title("October Fall-Back DST Hour vs Adjacent Hours")
    ax2.set_xlabel("Time Window")
    ax2.set_ylabel("Aggregate Total Power (MW)")

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return out_path


def _plot_seasonal_patterns(bundle: ProfilingBundle, out_path: Path) -> Path:
    tp = bundle.temporal_patterns
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 4.8))

    months = sorted(tp.monthly_mean_kw.keys())
    if months:
        m_means = [tp.monthly_mean_kw[m] / 1000.0 for m in months]
        m_maxs = [tp.monthly_max_kw[m] / 1000.0 for m in months]
        x = np.arange(len(months))
        ax1.plot(x, m_means, marker="o", ms=3, lw=1.6, label="Monthly Mean (MW)")
        ax1.plot(x, m_maxs, linestyle="--", lw=1.2, label="Monthly Peak (MW)")
        step = max(1, len(months) // 8)
        ax1.set_xticks(x[::step], months[::step], rotation=30, ha="right", fontsize=8)
        ax1.legend(loc="upper left")
    ax1.set_title("Monthly Mean and Peak Demand Evolution")
    ax1.set_xlabel("Month")
    ax1.set_ylabel("Total Power (MW)")

    hours = list(range(24))
    for season_name in ("Winter", "Spring", "Summer", "Autumn"):
        hr_map = tp.seasonal_hourly_mean_kw.get(season_name)
        if hr_map:
            vals = [hr_map.get(f"{h:02d}", 0.0) / 1000.0 for h in hours]
            ax2.plot(hours, vals, marker="o", ms=3, lw=1.6, label=season_name)
    ax2.set_xticks(hours[::2])
    ax2.set_title("Seasonal 24-Hour Load Profiles")
    ax2.set_xlabel("Hour of Day")
    ax2.set_ylabel("Mean Total Power (MW)")
    if tp.seasonal_hourly_mean_kw:
        ax2.legend(loc="upper left")

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return out_path
