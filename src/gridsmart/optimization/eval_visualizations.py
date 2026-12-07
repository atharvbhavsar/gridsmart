"""Comparative evaluation charts for Module 13 forecast-aware vs realized optimization."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from gridsmart.exceptions import ProcessingError


def generate_evaluation_charts(
    *,
    results_df: pd.DataFrame,
    sample_curves: list[dict[str, object]],
    figures_dir: Path,
) -> list[Path]:
    """Generate comparative forecast-vs-realized and error-impact charts."""
    if results_df.empty:
        raise ProcessingError("Cannot generate Module 13 figures from empty results")

    figures_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"axes.grid": True, "grid.alpha": 0.3})
    generated: list[Path] = []

    deployable = results_df[results_df["is_deployable"]].copy()
    methods = ["greedy", "milp"]
    levels = [
        lvl
        for lvl in ["limited_flexibility", "low", "medium", "high"]
        if lvl in deployable["scenario_level"].unique()
    ]

    # 1. Forecast vs Realized Peak Reduction by Flexibility Tier
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2))
    x = np.arange(len(levels))
    width = 0.35

    for ax, metric_col, title in zip(
        axes,
        ["forecast_peak_reduction_kw", "realized_peak_reduction_kw"],
        [
            "Mean Expected (Forecast) Peak Reduction (kW)",
            "Mean Realized (Actual Demand) Peak Reduction (kW)",
        ],
        strict=True,
    ):
        for m_idx, (m_name, color) in enumerate([("greedy", "#2980b9"), ("milp", "#27ae60")]):
            vals = [
                float(
                    deployable[
                        (deployable["scenario_level"] == lvl) & (deployable["method"] == m_name)
                    ][metric_col].mean()
                )
                for lvl in levels
            ]
            ax.bar(x + (m_idx - 0.5) * width, vals, width, label=m_name.upper(), color=color)
        ax.axhline(0.0, color="#111111", linewidth=0.9, linestyle="--")
        ax.set_xticks(x)
        ax.set_xticklabels(levels, rotation=15)
        ax.set_ylabel("Peak Reduction (kW)")
        ax.set_title(title)
        ax.legend()

    fig.tight_layout()
    p1 = figures_dir / "01_forecast_vs_realized_peak_reduction.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    generated.append(p1)

    # 2. Method Comparison Across Held-Out Days (High Flexibility Scenario)
    focus_lvl = "high" if "high" in levels else levels[-1]
    sub_lvl = results_df[results_df["scenario_level"] == focus_lvl].copy()
    days = sub_lvl["date"].drop_duplicates().tolist()
    x_d = np.arange(len(days))
    fig, ax = plt.subplots(figsize=(14, 5.5))
    plot_methods = [
        m for m in ["greedy", "milp", "milp_oracle_reference"] if m in sub_lvl["method"].unique()
    ]
    w_d = 0.25
    colors = {"greedy": "#2980b9", "milp": "#27ae60", "milp_oracle_reference": "#8e44ad"}
    labels = {
        "greedy": "Greedy (Forecast-Aware)",
        "milp": "MILP (Forecast-Aware)",
        "milp_oracle_reference": "Oracle MILP (Research Ref Only)",
    }
    for idx, m_name in enumerate(plot_methods):
        vals = [
            float(
                sub_lvl[(sub_lvl["date"] == d) & (sub_lvl["method"] == m_name)][
                    "realized_peak_reduction_kw"
                ].iloc[0]
            )
            for d in days
        ]
        ax.bar(
            x_d + (idx - (len(plot_methods) - 1) / 2.0) * w_d,
            vals,
            w_d,
            label=labels.get(m_name, m_name),
            color=colors.get(m_name, "#555555"),
        )
    ax.axhline(0.0, color="#111111", linestyle="--", linewidth=1.0)
    ax.set_xticks(x_d)
    ax.set_xticklabels(days, rotation=15)
    ax.set_ylabel("Realized Peak Reduction vs Original (kW)")
    ax.set_title(f"Realized Peak Reduction Across Held-Out Days ({focus_lvl} flexibility)")
    ax.legend()
    fig.tight_layout()
    p2 = figures_dir / "02_method_comparison_by_day.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    generated.append(p2)

    # 3. Forecast Error Impact on Realized Benefit
    milp_dep = deployable[deployable["method"].isin(methods)].copy()
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2))
    for m_name, color in [("greedy", "#2980b9"), ("milp", "#27ae60")]:
        m_df = milp_dep[milp_dep["method"] == m_name]
        axes[0].scatter(
            m_df["forecast_wape_pct"],
            m_df["realized_vs_forecast_gap_kw"],
            label=m_name.upper(),
            alpha=0.8,
            s=40,
            color=color,
        )
    axes[0].axhline(0.0, color="#111111", linestyle="--", linewidth=1.0)
    axes[0].set_title("Forecast Error vs Realized-Minus-Expected Peak Reduction")
    axes[0].set_xlabel("Day Forecast WAPE (%)")
    axes[0].set_ylabel("Realized - Forecast Peak Reduction (kW)")
    axes[0].legend()

    milp_only = deployable[deployable["method"] == "milp"]
    sh_vals = [
        float(milp_only[milp_only["scenario_level"] == lvl]["shifted_energy_kwh"].mean())
        for lvl in levels
    ]
    axes[1].bar(levels, sh_vals, color="#d35400", edgecolor="#222222")
    axes[1].set_title("Mean Shifted Flexible Energy (kWh) by Scenario Tier (MILP)")
    axes[1].set_ylabel("Shifted Energy (kWh)")
    axes[1].tick_params(axis="x", rotation=15)

    fig.tight_layout()
    p3 = figures_dir / "03_forecast_error_and_shifted_energy.png"
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    generated.append(p3)

    # 4. Realized Hourly Demand Curves for Sample Held-Out Days
    curves_to_plot = sample_curves[:2]
    if curves_to_plot:
        fig, axes = plt.subplots(
            len(curves_to_plot), 1, figsize=(13, 4.5 * len(curves_to_plot)), squeeze=False
        )
        hours = np.arange(24)
        for row_idx, curve in enumerate(curves_to_plot):
            ax = axes[row_idx, 0]
            ax.plot(
                hours,
                curve["actual_background_kw"],
                label="Actual Background B[t]",
                color="#7f8c8d",
                linestyle=":",
                linewidth=1.5,
            )
            ax.plot(
                hours,
                curve["realized_original_kw"],
                label="Realized Original (B + Unopt Flex)",
                color="#c0392b",
                linewidth=1.8,
            )
            ax.plot(
                hours,
                curve["realized_greedy_kw"],
                label="Realized Greedy",
                color="#2980b9",
                linestyle="--",
                linewidth=1.6,
            )
            ax.plot(
                hours,
                curve["realized_milp_kw"],
                label="Realized MILP (Forecast-Aware)",
                color="#27ae60",
                linewidth=2.0,
            )
            ax.set_title(
                f"Realized 24h Demand Curve: {curve['date']} ({curve['day_category']}, "
                f"{curve['scenario_level']} flex, WAPE={curve['forecast_wape_pct']:.2f}%)"
            )
            ax.set_xlabel("Hour of Day (0-23)")
            ax.set_ylabel("Total Demand (kW)")
            ax.set_xticks(range(0, 24, 2))
            ax.legend(loc="upper right", fontsize=8.5)
        fig.tight_layout()
        p4 = figures_dir / "04_realized_daily_load_curves.png"
        fig.savefig(p4, dpi=150)
        plt.close(fig)
        generated.append(p4)

    return generated
