"""Formal PDF report generators for GridSmart GreenView Residency."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402


def build_flexible_device_pdf(opt_result: dict[str, Any]) -> bytes:
    """Generate formal PDF report of rescheduled flexible appliances only."""
    buf = io.BytesIO()
    shifted = [r for r in opt_result.get("device_recommendations", []) if r.get("was_shifted")]
    forecast_date = str(opt_result.get("forecast_date", ""))
    flex_level = str(opt_result.get("flexibility_level", "default")).title()
    flex_pct = float(opt_result.get("flexibility_share_pct", 0.0))
    orig_pk = float(opt_result.get("original_peak_kw", 0.0))
    opt_pk = float(opt_result.get("optimized_peak_kw", 0.0))
    red_kw = float(opt_result.get("peak_reduction_kw", 0.0))
    red_pct = float(opt_result.get("peak_reduction_pct", 0.0))
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    rows_per_page = 24
    pages = max(1, (len(shifted) + rows_per_page - 1) // rows_per_page)

    with PdfPages(buf) as pdf:
        for page_idx in range(pages):
            fig = plt.figure(figsize=(11.0, 8.5), facecolor="white")
            ax = fig.add_axes([0.04, 0.06, 0.92, 0.88])
            ax.axis("off")

            # Header
            ax.text(
                0.0,
                0.98,
                "GridSmart — Flexible Device Schedule Report",
                fontsize=15,
                fontweight="bold",
                color="#0f172a",
                va="top",
            )
            ax.text(
                0.0,
                0.935,
                (
                    f"Building: GreenView Residency (200 Flats)  |  Date: {forecast_date}  |  "
                    f"Flexibility Mode: {flex_level} ({flex_pct:.1f}% energy share)"
                ),
                fontsize=9.5,
                color="#334155",
                va="top",
            )
            ax.text(
                0.0,
                0.90,
                (
                    f"Original Peak: {orig_pk:.2f} kW   ->   Optimized Peak: {opt_pk:.2f} kW   |   "
                    f"Reduction: {red_kw:.2f} kW ({red_pct:.2f}%)   |   "
                    f"Rescheduled Appliances: {len(shifted)}"
                ),
                fontsize=9.5,
                fontweight="bold",
                color="#047857",
                va="top",
            )

            chunk = shifted[page_idx * rows_per_page : (page_idx + 1) * rows_per_page]
            if not chunk:
                ax.text(
                    0.5,
                    0.55,
                    "No schedule changes required for this optimization run.",
                    fontsize=12,
                    color="#475569",
                    ha="center",
                    va="center",
                )
            else:
                col_labels = [
                    "Flat",
                    "Resident",
                    "Flexible Appliance",
                    "Power\n(kW)",
                    "Dur\n(h)",
                    "Original Time",
                    "Recommended Time",
                    "Energy\n(kWh)",
                    "Status",
                ]
                cell_text = [
                    [
                        str(r["flat_number"]),
                        str(r["resident_name"])[:18],
                        str(r["appliance_name"]),
                        f"{float(r['power_kw']):.2f}",
                        str(r["required_duration_hours"]),
                        str(r["original_time"]),
                        str(r["recommended_time"]),
                        f"{float(r['required_energy_kwh']):.2f}",
                        "Shifted",
                    ]
                    for r in chunk
                ]
                tbl = ax.table(
                    cellText=cell_text,
                    colLabels=col_labels,
                    colWidths=[0.06, 0.14, 0.16, 0.07, 0.05, 0.16, 0.17, 0.08, 0.11],
                    loc="upper center",
                    bbox=[0.0, 0.06, 1.0, 0.80],
                    cellLoc="left",
                )
                tbl.auto_set_font_size(False)
                tbl.set_fontsize(8.0)
                for (row_i, _col_i), cell in tbl.get_celld().items():
                    cell.set_edgecolor("#cbd5e1")
                    if row_i == 0:
                        cell.set_facecolor("#1e3a8a")
                        cell.set_text_props(color="white", fontweight="bold")
                    elif row_i % 2 == 0:
                        cell.set_facecolor("#f8fafc")
                    else:
                        cell.set_facecolor("white")

            ax.text(
                0.0,
                0.01,
                (
                    f"Generated {generated_at} — Synthetic demo output "
                    "(Energy conserved; zero cost terms)"
                ),
                fontsize=8,
                color="#64748b",
            )
            ax.text(
                1.0,
                0.01,
                f"Page {page_idx + 1} of {pages}",
                fontsize=8,
                color="#64748b",
                ha="right",
            )
            pdf.savefig(fig)
            plt.close(fig)

    return buf.getvalue()


def build_demand_forecast_pdf(
    forecast_result: dict[str, Any],
    eval_summary: dict[str, Any] | None = None,
) -> bytes:
    """Generate formal 2-page Demand Forecast PDF with Actual vs Predicted chart & hourly table."""
    buf = io.BytesIO()
    preds = forecast_result.get("predictions", [])
    scope = str(forecast_result.get("scope", "building")).title()
    target_id = str(forecast_result.get("target_id", "GreenView Residency"))
    forecast_date = str(forecast_result.get("forecast_date", ""))
    has_actuals = bool(forecast_result.get("has_actuals", False))
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    hours = [p["hour"] for p in preds]
    pred_vals = [float(p["predicted_kw"]) for p in preds]
    act_vals = [p.get("actual_kw") for p in preds]

    with PdfPages(buf) as pdf:
        # Page 1: Summary + Actual vs Predicted Demand Graph
        fig = plt.figure(figsize=(11.0, 8.5), facecolor="white")
        ax_hdr = fig.add_axes([0.06, 0.72, 0.88, 0.23])
        ax_hdr.axis("off")

        ax_hdr.text(
            0.0,
            0.95,
            f"GridSmart — 24-Hour {scope} Demand Forecast Report",
            fontsize=15,
            fontweight="bold",
            color="#0f172a",
            va="top",
        )
        ax_hdr.text(
            0.0,
            0.73,
            f"Target: {target_id}   |   Forecast Date: {forecast_date}   |   "
            f"Category: {forecast_result.get('date_category', 'synthetic')}",
            fontsize=9.5,
            color="#334155",
            va="top",
        )

        pred_pk_kw = forecast_result.get("predicted_peak_kw")
        pred_pk_hr = forecast_result.get("predicted_peak_hour")
        act_pk_kw = forecast_result.get("actual_peak_kw")
        act_pk_hr = forecast_result.get("actual_peak_hour")
        daily_kwh = forecast_result.get("predicted_daily_kwh")
        days_beyond = int(forecast_result.get("days_beyond_dataset", 0) or 0)

        peak_line = f"Predicted Peak: {pred_pk_kw} kW at {pred_pk_hr}"
        if daily_kwh is not None:
            peak_line += f"   |   Predicted Daily Energy: {daily_kwh} kWh"
        if act_pk_kw is not None:
            peak_line += f"   |   Actual Peak: {act_pk_kw} kW at {act_pk_hr}"
        ax_hdr.text(0.0, 0.50, peak_line, fontsize=10, fontweight="bold", color="#1e3a8a", va="top")

        mae = forecast_result.get("mae_kw")
        rmse = forecast_result.get("rmse_kw")
        mape = forecast_result.get("mape_pct")
        wape = forecast_result.get("wape_pct")
        r2 = forecast_result.get("r2_score")
        if mae is not None:
            metrics_line = (
                f"Day Accuracy — MAE: {mae} kW | RMSE: {rmse} kW | "
                f"MAPE: {mape}% | WAPE: {wape}% | R2: {r2}"
            )
        elif eval_summary and "building_test_metrics" in eval_summary:
            bm = eval_summary["building_test_metrics"]
            metrics_line = (
                f"Actual readings unavailable ({days_beyond}d beyond 2026-05-31). "
                f"1d test ref: MAE {bm.get('mae_kw')} kW | WAPE {bm.get('wape_pct')}% | "
                f"R2 {bm.get('r2_score')}."
            )
        else:
            metrics_line = "Actual electricity readings are not yet available for this date."
        ax_hdr.text(0.0, 0.28, metrics_line, fontsize=8.8, color="#334155", va="top")

        # Demand Chart
        ax_plt = fig.add_axes([0.08, 0.12, 0.86, 0.56])
        x_idx = list(range(len(hours)))
        ax_plt.plot(
            x_idx,
            pred_vals,
            color="#2563eb",
            linewidth=2.4,
            marker="o",
            markersize=4,
            label="Predicted Demand (kW)",
        )
        if has_actuals and all(v is not None for v in act_vals):
            act_f = [float(v) for v in act_vals]
            ax_plt.plot(
                x_idx,
                act_f,
                color="#0f172a",
                linewidth=2.0,
                linestyle="--",
                label="Actual Demand (kW)",
            )
            pk_a_idx = max(range(len(act_f)), key=lambda i: act_f[i])
            ax_plt.scatter(
                [pk_a_idx],
                [act_f[pk_a_idx]],
                color="#dc2626",
                s=75,
                zorder=5,
                label=f"Actual Peak ({act_f[pk_a_idx]:.2f} kW @ {hours[pk_a_idx]})",
            )

        pk_p_idx = max(range(len(pred_vals)), key=lambda i: pred_vals[i]) if pred_vals else 0
        if pred_vals:
            ax_plt.scatter(
                [pk_p_idx],
                [pred_vals[pk_p_idx]],
                color="#1d4ed8",
                s=75,
                zorder=5,
                label=f"Predicted Peak ({pred_vals[pk_p_idx]:.2f} kW @ {hours[pk_p_idx]})",
            )

        ax_plt.set_title("24-Hour Actual vs Predicted Electricity Demand", fontsize=11, pad=10)
        ax_plt.set_xticks(x_idx[::2])
        ax_plt.set_xticklabels([hours[i] for i in x_idx[::2]], fontsize=8.5)
        ax_plt.set_xlabel("Hour of Day", fontsize=9.5)
        ax_plt.set_ylabel("Demand (kW)", fontsize=9.5)
        ax_plt.grid(True, linestyle=":", alpha=0.6, color="#cbd5e1")
        ax_plt.legend(loc="upper left", fontsize=8.5, frameon=True)

        fig.text(
            0.06,
            0.03,
            f"Generated {generated_at} — Synthetic GreenView Residency demonstration forecast",
            fontsize=8,
            color="#64748b",
        )
        fig.text(0.94, 0.03, "Page 1 of 2", fontsize=8, color="#64748b", ha="right")
        pdf.savefig(fig)
        plt.close(fig)

        # Page 2: 24-Hour Demand Forecast Table
        fig2 = plt.figure(figsize=(11.0, 8.5), facecolor="white")
        ax2 = fig2.add_axes([0.06, 0.08, 0.88, 0.86])
        ax2.axis("off")
        ax2.text(
            0.0,
            0.98,
            f"24-Hour Demand Forecast Table — {target_id} ({forecast_date})",
            fontsize=13,
            fontweight="bold",
            color="#0f172a",
            va="top",
        )

        col_labels = ["Hour", "Timestamp", "Predicted (kW)", "Actual (kW)", "Difference (kW)"]
        cell_rows = []
        for p in preds:
            pr = float(p["predicted_kw"])
            ac = p.get("actual_kw")
            ac_str = f"{float(ac):.2f}" if ac is not None else "—"
            diff_str = f"{(pr - float(ac)):+.2f}" if ac is not None else "—"
            cell_rows.append([p["hour"], p["timestamp"], f"{pr:.2f}", ac_str, diff_str])

        tbl2 = ax2.table(
            cellText=cell_rows,
            colLabels=col_labels,
            colWidths=[0.12, 0.30, 0.20, 0.20, 0.18],
            loc="upper center",
            bbox=[0.0, 0.05, 1.0, 0.88],
            cellLoc="center",
        )
        tbl2.auto_set_font_size(False)
        tbl2.set_fontsize(8.5)
        for (row_i, _col_i), cell in tbl2.get_celld().items():
            cell.set_edgecolor("#cbd5e1")
            if row_i == 0:
                cell.set_facecolor("#1e3a8a")
                cell.set_text_props(color="white", fontweight="bold")
            elif row_i % 2 == 0:
                cell.set_facecolor("#f8fafc")
            else:
                cell.set_facecolor("white")

        fig2.text(
            0.06,
            0.03,
            f"Generated {generated_at} — Synthetic GreenView Residency demonstration forecast",
            fontsize=8,
            color="#64748b",
        )
        fig2.text(0.94, 0.03, "Page 2 of 2", fontsize=8, color="#64748b", ha="right")
        pdf.savefig(fig2)
        plt.close(fig2)

    return buf.getvalue()
