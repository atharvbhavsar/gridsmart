"""Visualization generation for Module 07 walk-forward forecasting evaluation."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

from gridsmart.exceptions import ProcessingError

_MODEL_PALETTE: dict[str, str] = {
    "seasonal_naive_24h": "#7f8c8d",
    "seasonal_naive_168h": "#95a5a6",
    "linear_regression": "#2980b9",
    "random_forest": "#27ae60",
    "xgboost": "#d35400",
}


def _color_for(model_name: str, idx: int) -> str:
    fallback = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd"]
    return _MODEL_PALETTE.get(model_name, fallback[idx % len(fallback)])


def generate_forecast_visualizations(
    *,
    comparison_df: pd.DataFrame,
    predictions_df: pd.DataFrame,
    daily_errors_df: pd.DataFrame,
    hourly_errors_df: pd.DataFrame,
    figures_dir: Path,
) -> list[Path]:
    """Generate all Module 07 model comparison, actual-vs-predicted, residual, and error plots."""
    if comparison_df.empty or predictions_df.empty:
        raise ProcessingError("Cannot generate visualizations from empty evaluation outputs")

    figures_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []

    plt.rcParams.update({"axes.grid": True, "grid.alpha": 0.3})

    # 1. Model Comparison: WAPE (%) & RMSE (kW) + Peak Error & Timing
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))
    models = comparison_df["model_name"].tolist()
    colors = [_color_for(name, i) for i, name in enumerate(models)]

    wape_vals = comparison_df["wape_pct"].fillna(0.0).to_numpy()
    bars0 = axes[0].bar(models, wape_vals, color=colors, edgecolor="#222222", linewidth=0.6)
    axes[0].set_title("Validation WAPE (%) by Model (24h Walk-Forward)")
    axes[0].set_ylabel("WAPE (%)")
    axes[0].tick_params(axis="x", rotation=20)
    for bar, val in zip(bars0, wape_vals, strict=True):
        axes[0].text(
            bar.get_x() + bar.get_width() / 2.0,
            bar.get_height(),
            f"{val:.2f}%",
            ha="center",
            va="bottom",
            fontsize=8,
        )

    peak_err_vals = comparison_df["mean_abs_peak_magnitude_error_kw"].to_numpy()
    bars1 = axes[1].bar(models, peak_err_vals, color=colors, edgecolor="#222222", linewidth=0.6)
    axes[1].set_title("Mean Daily Peak Magnitude Error (kW)")
    axes[1].set_ylabel("Mean |Pred Peak - Actual Peak| (kW)")
    axes[1].tick_params(axis="x", rotation=20)
    for bar, val in zip(bars1, peak_err_vals, strict=True):
        axes[1].text(
            bar.get_x() + bar.get_width() / 2.0,
            bar.get_height(),
            f"{val:.1f}",
            ha="center",
            va="bottom",
            fontsize=8,
        )

    fig.tight_layout()
    p1 = figures_dir / "01_model_comparison_wape_peak.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    generated.append(p1)

    # 2. Actual vs Predicted (First 7 Validation Days & Peak Validation Week)
    preds = predictions_df.copy()
    preds["timestamp_start"] = pd.to_datetime(preds["timestamp_start"])
    preds = preds.sort_values("timestamp_start")

    best_model = str(comparison_df.iloc[0]["model_name"])
    display_models = [best_model]
    for candidate in ["xgboost", "random_forest", "linear_regression", "seasonal_naive_24h"]:
        if candidate in models and candidate not in display_models:
            display_models.append(candidate)
        if len(display_models) >= 3:
            break
    if "seasonal_naive_24h" in models and "seasonal_naive_24h" not in display_models:
        display_models[-1] = "seasonal_naive_24h"

    first_ts = preds["timestamp_start"].min()
    first_week_end = first_ts + pd.Timedelta(days=7)

    actual_series = preds[preds["model_name"] == best_model][
        ["timestamp_start", "actual_kw"]
    ].drop_duplicates()
    peak_idx = int(actual_series["actual_kw"].idxmax())
    peak_ts = pd.Timestamp(actual_series.loc[peak_idx, "timestamp_start"])
    peak_week_start = max(first_ts, peak_ts.floor("D") - pd.Timedelta(days=3))
    peak_week_end = peak_week_start + pd.Timedelta(days=7)

    fig, axes = plt.subplots(2, 1, figsize=(14, 8), sharey=False)
    for ax, (w_start, w_end, title_prefix) in zip(
        axes,
        [
            (first_ts, first_week_end, "First Validation Week"),
            (peak_week_start, peak_week_end, "Peak-Demand Validation Week"),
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
        for idx, m_name in enumerate(display_models):
            m_slice = preds[
                (preds["model_name"] == m_name)
                & (preds["timestamp_start"] >= w_start)
                & (preds["timestamp_start"] < w_end)
            ]
            ax.plot(
                m_slice["timestamp_start"],
                m_slice["predicted_kw"],
                label=f"{m_name}",
                color=_color_for(m_name, idx),
                linewidth=1.5,
                linestyle="--" if "naive" in m_name else "-",
                alpha=0.9,
            )
        ax.set_title(
            f"{title_prefix}: Actual vs 24h Walk-Forward Forecast "
            f"({w_start.strftime('%Y-%m-%d')} to {w_end.strftime('%Y-%m-%d')})"
        )
        ax.set_ylabel("Hourly Community Load (kW)")
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
        ax.legend(loc="upper right", ncol=2, fontsize=8)

    fig.tight_layout()
    p2 = figures_dir / "02_actual_vs_predicted_sample_weeks.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    generated.append(p2)

    # 3. Residual Analysis for Best Model
    best_preds = preds[preds["model_name"] == best_model].copy()
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.8))

    axes[0].plot(
        best_preds["timestamp_start"],
        best_preds["residual_kw"],
        color=_color_for(best_model, 0),
        linewidth=0.7,
        alpha=0.85,
    )
    axes[0].axhline(0.0, color="#111111", linestyle="--", linewidth=1.0)
    axes[0].set_title(f"{best_model}: Residuals Over Validation Period")
    axes[0].set_ylabel("Residual (Actual - Predicted, kW)")
    axes[0].xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    axes[0].tick_params(axis="x", rotation=20)

    axes[1].hist(
        best_preds["residual_kw"],
        bins=40,
        color=_color_for(best_model, 0),
        edgecolor="#222222",
        alpha=0.8,
    )
    axes[1].axvline(0.0, color="#111111", linestyle="--", linewidth=1.0)
    axes[1].set_title(f"{best_model}: Residual Distribution")
    axes[1].set_xlabel("Residual (Actual - Predicted, kW)")
    axes[1].set_ylabel("Hour Count")

    axes[2].scatter(
        best_preds["predicted_kw"],
        best_preds["residual_kw"],
        s=8,
        alpha=0.35,
        color=_color_for(best_model, 0),
    )
    axes[2].axhline(0.0, color="#111111", linestyle="--", linewidth=1.0)
    axes[2].set_title(f"{best_model}: Residuals vs Predicted Load")
    axes[2].set_xlabel("Predicted Community Load (kW)")
    axes[2].set_ylabel("Residual (Actual - Predicted, kW)")

    fig.tight_layout()
    p3 = figures_dir / "03_residual_analysis.png"
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    generated.append(p3)

    # 4. Hourly Error Profile & Daily Window WAPE
    fig, axes = plt.subplots(1, 2, figsize=(15, 5.2))
    for idx, m_name in enumerate(models):
        h_slice = hourly_errors_df[hourly_errors_df["model_name"] == m_name].sort_values(
            "hour_of_day"
        )
        axes[0].plot(
            h_slice["hour_of_day"],
            h_slice["mae_kw"],
            marker="o",
            markersize=3.5,
            linewidth=1.5,
            label=m_name,
            color=_color_for(m_name, idx),
        )
    axes[0].set_title("Hourly Validation MAE (kW) Across Hour of Day")
    axes[0].set_xlabel("Hour of Day (0-23)")
    axes[0].set_ylabel("MAE (kW)")
    axes[0].set_xticks(range(0, 24, 2))
    axes[0].legend(fontsize=8)

    daily_plot = daily_errors_df.copy()
    daily_plot["forecast_origin"] = pd.to_datetime(daily_plot["forecast_origin"])
    for idx, m_name in enumerate(models):
        d_slice = daily_plot[daily_plot["model_name"] == m_name].sort_values("forecast_origin")
        axes[1].plot(
            d_slice["forecast_origin"],
            d_slice["wape_pct"],
            linewidth=1.1,
            alpha=0.85,
            label=m_name,
            color=_color_for(m_name, idx),
        )
    axes[1].set_title("Daily 24h Window WAPE (%) Across Validation Origins")
    axes[1].set_xlabel("Forecast Origin Date")
    axes[1].set_ylabel("Daily Window WAPE (%)")
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    axes[1].tick_params(axis="x", rotation=20)
    axes[1].legend(fontsize=8)

    fig.tight_layout()
    p4 = figures_dir / "04_hourly_and_daily_errors.png"
    fig.savefig(p4, dpi=150)
    plt.close(fig)
    generated.append(p4)

    return generated
