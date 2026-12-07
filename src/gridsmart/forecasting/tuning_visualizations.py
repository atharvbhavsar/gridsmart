"""Visualization generation for Module 08 hyperparameter tuning and held-out test evaluation."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

from gridsmart.exceptions import ProcessingError


def generate_tuning_and_test_visualizations(
    *,
    leaderboard_df: pd.DataFrame,
    selected_trial_id: str,
    test_comparison_df: pd.DataFrame,
    test_predictions_df: pd.DataFrame,
    test_horizon_df: pd.DataFrame,
    test_hourly_df: pd.DataFrame,
    test_daytype_df: pd.DataFrame,
    test_seasonal_df: pd.DataFrame,
    figures_dir: Path,
) -> list[Path]:
    """Generate validation tuning leaderboard and held-out test diagnostic plots."""
    if leaderboard_df.empty or test_predictions_df.empty:
        raise ProcessingError("Cannot generate Module 08 figures from empty DataFrames")

    figures_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"axes.grid": True, "grid.alpha": 0.3})
    generated: list[Path] = []

    # 1. Validation Tuning Leaderboard
    lb = leaderboard_df.sort_values("wape_pct", ascending=True).copy()
    trial_labels = lb["trial_id"].tolist()[::-1]
    wape_vals = lb["wape_pct"].fillna(0.0).to_numpy()[::-1]
    peak_vals = lb["mean_abs_peak_magnitude_error_kw"].to_numpy()[::-1]
    colors = [
        "#d35400" if tid == selected_trial_id else ("#7f8c8d" if "naive" in tid else "#2980b9")
        for tid in trial_labels
    ]

    fig_h = max(5.5, 0.38 * len(trial_labels))
    fig, axes = plt.subplots(1, 2, figsize=(15, fig_h))
    bars0 = axes[0].barh(trial_labels, wape_vals, color=colors, edgecolor="#222222", linewidth=0.5)
    axes[0].set_title("Validation Walk-Forward WAPE (%) Across Tuning Budget")
    axes[0].set_xlabel("Validation WAPE (%)")
    for bar, val in zip(bars0, wape_vals, strict=True):
        axes[0].text(
            val,
            bar.get_y() + bar.get_height() / 2.0,
            f" {val:.3f}%",
            va="center",
            fontsize=7.5,
        )

    bars1 = axes[1].barh(trial_labels, peak_vals, color=colors, edgecolor="#222222", linewidth=0.5)
    axes[1].set_title("Validation Mean Daily Peak Magnitude Error (kW)")
    axes[1].set_xlabel("Mean |Pred Peak - Actual Peak| (kW)")
    axes[1].set_yticklabels([])
    for bar, val in zip(bars1, peak_vals, strict=True):
        axes[1].text(
            val,
            bar.get_y() + bar.get_height() / 2.0,
            f" {val:,.0f}",
            va="center",
            fontsize=7.5,
        )

    fig.tight_layout()
    p1 = figures_dir / "01_validation_tuning_trials.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    generated.append(p1)

    # 2. Held-Out Test Actual vs Predicted (First Test Week & Peak Test Week)
    preds = test_predictions_df.copy()
    preds["timestamp_start"] = pd.to_datetime(preds["timestamp_start"])
    preds = preds.sort_values("timestamp_start")

    final_model_label = str(test_comparison_df.iloc[0]["model_name"])
    # Ensure frozen model is plotted alongside seasonal_naive_24h regardless of rank
    frozen_candidates = [
        m for m in test_comparison_df["model_name"].tolist() if not m.startswith("seasonal_naive")
    ]
    frozen_name = frozen_candidates[0] if frozen_candidates else final_model_label

    actual_series = preds[preds["model_name"] == frozen_name][
        ["timestamp_start", "actual_kw"]
    ].drop_duplicates()
    first_ts = actual_series["timestamp_start"].min()
    first_week_end = first_ts + pd.Timedelta(days=7)

    peak_idx = int(actual_series["actual_kw"].idxmax())
    peak_ts = pd.Timestamp(actual_series.loc[peak_idx, "timestamp_start"])
    peak_week_start = max(first_ts, peak_ts.floor("D") - pd.Timedelta(days=3))
    peak_week_end = peak_week_start + pd.Timedelta(days=7)

    fig, axes = plt.subplots(2, 1, figsize=(14, 8))
    for ax, (w_start, w_end, title_prefix) in zip(
        axes,
        [
            (first_ts, first_week_end, "First Held-Out Test Week"),
            (peak_week_start, peak_week_end, "Peak-Load Held-Out Test Week"),
        ],
        strict=True,
    ):
        act_slice = actual_series[
            (actual_series["timestamp_start"] >= w_start)
            & (actual_series["timestamp_start"] < w_end)
        ]
        ax.plot(
            act_slice["timestamp_start"],
            act_slice["actual_kw"],
            label="Actual Demand (kW)",
            color="#111111",
            linewidth=2.0,
        )
        for m_name, color, ls in [
            (frozen_name, "#d35400", "-"),
            ("seasonal_naive_24h", "#7f8c8d", "--"),
        ]:
            m_slice = preds[
                (preds["model_name"] == m_name)
                & (preds["timestamp_start"] >= w_start)
                & (preds["timestamp_start"] < w_end)
            ]
            if not m_slice.empty:
                ax.plot(
                    m_slice["timestamp_start"],
                    m_slice["predicted_kw"],
                    label=m_name,
                    color=color,
                    linewidth=1.6,
                    linestyle=ls,
                )
        ax.set_title(
            f"{title_prefix}: Actual vs Frozen 24h Forecast "
            f"({w_start.strftime('%Y-%m-%d')} to {w_end.strftime('%Y-%m-%d')})"
        )
        ax.set_ylabel("Hourly Community Load (kW)")
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
        ax.legend(loc="upper right", fontsize=9)

    fig.tight_layout()
    p2 = figures_dir / "02_test_actual_vs_predicted.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    generated.append(p2)

    # 3. Held-Out Test Residual Analysis
    frozen_preds = preds[preds["model_name"] == frozen_name]
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.8))
    axes[0].plot(
        frozen_preds["timestamp_start"],
        frozen_preds["residual_kw"],
        color="#d35400",
        linewidth=0.7,
        alpha=0.85,
    )
    axes[0].axhline(0.0, color="#111111", linestyle="--", linewidth=1.0)
    axes[0].set_title(f"{frozen_name}: Test Residuals Over Time")
    axes[0].set_ylabel("Residual (Actual - Predicted, kW)")
    axes[0].xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    axes[0].tick_params(axis="x", rotation=20)

    axes[1].hist(
        frozen_preds["residual_kw"],
        bins=40,
        color="#d35400",
        edgecolor="#222222",
        alpha=0.8,
    )
    axes[1].axvline(0.0, color="#111111", linestyle="--", linewidth=1.0)
    axes[1].set_title(f"{frozen_name}: Test Residual Distribution")
    axes[1].set_xlabel("Residual (Actual - Predicted, kW)")
    axes[1].set_ylabel("Hour Count")

    axes[2].scatter(
        frozen_preds["predicted_kw"],
        frozen_preds["residual_kw"],
        s=8,
        alpha=0.35,
        color="#d35400",
    )
    axes[2].axhline(0.0, color="#111111", linestyle="--", linewidth=1.0)
    axes[2].set_title(f"{frozen_name}: Test Residuals vs Predicted")
    axes[2].set_xlabel("Predicted Community Load (kW)")
    axes[2].set_ylabel("Residual (Actual - Predicted, kW)")

    fig.tight_layout()
    p3 = figures_dir / "03_test_residual_analysis.png"
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    generated.append(p3)

    # 4. Held-Out Test Horizon, Hour-of-Day, Day-Type & Seasonal Breakdown
    fig, axes = plt.subplots(2, 2, figsize=(14, 9))

    for m_name, color, ls in [
        (frozen_name, "#d35400", "-"),
        ("seasonal_naive_24h", "#7f8c8d", "--"),
    ]:
        h_slice = test_horizon_df[test_horizon_df["model_name"] == m_name].sort_values(
            "horizon_step"
        )
        if not h_slice.empty:
            axes[0, 0].plot(
                h_slice["horizon_step"],
                h_slice["wape_pct"],
                marker="o",
                markersize=3.5,
                label=m_name,
                color=color,
                linestyle=ls,
            )
    axes[0, 0].set_title("Test WAPE (%) by Forecast Horizon Step (1-24h)")
    axes[0, 0].set_xlabel("Horizon Lead Step (hours)")
    axes[0, 0].set_ylabel("WAPE (%)")
    axes[0, 0].legend(fontsize=8.5)

    for m_name, color, ls in [
        (frozen_name, "#d35400", "-"),
        ("seasonal_naive_24h", "#7f8c8d", "--"),
    ]:
        hr_slice = test_hourly_df[test_hourly_df["model_name"] == m_name].sort_values("hour_of_day")
        if not hr_slice.empty:
            axes[0, 1].plot(
                hr_slice["hour_of_day"],
                hr_slice["mae_kw"],
                marker="o",
                markersize=3.5,
                label=m_name,
                color=color,
                linestyle=ls,
            )
    axes[0, 1].set_title("Test MAE (kW) by Hour of Day (0-23)")
    axes[0, 1].set_xlabel("Hour of Day")
    axes[0, 1].set_ylabel("MAE (kW)")
    axes[0, 1].legend(fontsize=8.5)

    dt_frozen = test_daytype_df[test_daytype_df["model_name"] == frozen_name]
    axes[1, 0].bar(
        dt_frozen["day_type"],
        dt_frozen["wape_pct"].fillna(0.0),
        color=["#2980b9", "#27ae60"],
        edgecolor="#222222",
    )
    axes[1, 0].set_title(f"{frozen_name}: Test WAPE (%) Weekday vs Weekend")
    axes[1, 0].set_ylabel("WAPE (%)")

    sn_frozen = test_seasonal_df[test_seasonal_df["model_name"] == frozen_name]
    axes[1, 1].bar(
        sn_frozen["season"],
        sn_frozen["wape_pct"].fillna(0.0),
        color="#8e44ad",
        edgecolor="#222222",
    )
    axes[1, 1].set_title(f"{frozen_name}: Test WAPE (%) by Season")
    axes[1, 1].set_ylabel("WAPE (%)")

    fig.tight_layout()
    p4 = figures_dir / "04_test_horizon_and_subgroup_errors.png"
    fig.savefig(p4, dpi=150)
    plt.close(fig)
    generated.append(p4)

    return generated
