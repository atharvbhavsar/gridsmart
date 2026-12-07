"""Module 13 forecast-aware vs realized MILP & greedy evaluation experiment runner."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from gridsmart.exceptions import DataValidationError, ProcessingError
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.forecasting.metrics import compute_regression_metrics
from gridsmart.forecasting.schemas import ForecastResponse
from gridsmart.logging import get_logger
from gridsmart.optimization.device_config import DeviceSettings, load_device_settings
from gridsmart.optimization.device_schemas import (
    FlexibleDevice,
    FlexibleLoadScenario,
    ScenarioLevel,
)
from gridsmart.optimization.device_simulator import (
    compute_device_profiles_and_totals,
    generate_simulated_devices,
)
from gridsmart.optimization.eval_config import (
    EvaluationDayConfig,
    EvaluationSettings,
    load_evaluation_settings,
)
from gridsmart.optimization.eval_visualizations import generate_evaluation_charts
from gridsmart.optimization.greedy import solve_greedy_schedule
from gridsmart.optimization.milp_config import OptimizationSettings, load_optimization_settings
from gridsmart.optimization.milp_optimizer import optimize_peak_load, validate_optimized_schedule


@dataclass(frozen=True)
class EvaluationExperimentResult:
    """Outputs and summary DataFrames from Module 13 evaluation suite."""

    results_df: pd.DataFrame
    summary_by_method_df: pd.DataFrame
    summary_by_day_df: pd.DataFrame
    results_csv_path: Path
    results_json_path: Path
    report_md_path: Path
    figure_paths: list[Path]


def build_limited_flexibility_scenario(base: FlexibleLoadScenario) -> FlexibleLoadScenario:
    """Restrict every device strictly to its original schedule hours (zero shifting slack)."""
    locked_devices: list[FlexibleDevice] = []
    for dev in base.devices:
        if dev.enabled:
            active = [h for h, v in enumerate(dev.original_schedule) if v == 1]
            earliest_step = active[0]
            deadline_step = active[-1] + 1
            allowed = active
            earliest_dt = base.timestamps[earliest_step]
            deadline_dt = base.timestamps[deadline_step - 1] + timedelta(hours=1)
        else:
            earliest_step = dev.earliest_step
            deadline_step = dev.deadline_step
            allowed = dev.allowed_intervals
            earliest_dt = dev.earliest_start_time
            deadline_dt = dev.completion_deadline

        locked_devices.append(
            dev.model_copy(
                update={
                    "earliest_step": earliest_step,
                    "deadline_step": deadline_step,
                    "earliest_start_time": earliest_dt,
                    "completion_deadline": deadline_dt,
                    "allowed_intervals": allowed,
                }
            )
        )

    return base.model_copy(
        update={
            "scenario_id": f"{base.scenario_id}_limited",
            "devices": locked_devices,
        }
    )


def _load_factor(avg_kw: float, peak_kw: float) -> float | None:
    return float(avg_kw / peak_kw) if peak_kw > 0.0 else None


def _compute_shifted_kwh(
    devices: list[FlexibleDevice], schedules_by_id: dict[str, list[int]]
) -> float:
    total = 0.0
    for dev in devices:
        if not dev.enabled:
            continue
        opt_s = schedules_by_id[dev.device_id]
        l1_hours = sum(abs(int(opt_s[h]) - int(dev.original_schedule[h])) for h in range(24))
        total += 0.5 * l1_hours * dev.rated_power_kw
    return float(total)


def _evaluate_schedule_on_forecast_and_actual(
    *,
    method_name: str,
    is_deployable: bool,
    day_cfg: EvaluationDayConfig,
    scenario_level_label: str,
    forecast_scenario: FlexibleLoadScenario,
    actual_bg_kw: list[float],
    schedules_by_id: dict[str, list[int]],
    status: str,
    is_valid: bool,
    solve_time_s: float,
    forecast_wape_pct: float,
    forecast_peak_err_kw: float,
) -> dict[str, object]:
    """Score one method's schedules separately against predicted B_pred and actual B_actual."""
    actual_scenario_ref = forecast_scenario.model_copy(
        update={"background_demand_kw": actual_bg_kw}
    )

    violations = (
        validate_optimized_schedule(
            actual_scenario_ref,
            schedules_by_id=schedules_by_id,
            solver_demand_kw=compute_device_profiles_and_totals(
                actual_bg_kw, forecast_scenario.devices, schedules_by_id=schedules_by_id
            )[2],
            hard_capacity_kw=None,
        )
        if is_valid
        else ["invalid_or_infeasible_schedule"]
    )

    _, f_orig_flex, f_orig_tot = compute_device_profiles_and_totals(
        forecast_scenario.background_demand_kw, forecast_scenario.devices
    )
    _, f_meth_flex, f_meth_tot = compute_device_profiles_and_totals(
        forecast_scenario.background_demand_kw,
        forecast_scenario.devices,
        schedules_by_id=schedules_by_id,
    )
    _, a_orig_flex, a_orig_tot = compute_device_profiles_and_totals(
        actual_bg_kw, forecast_scenario.devices
    )
    _, a_meth_flex, a_meth_tot = compute_device_profiles_and_totals(
        actual_bg_kw, forecast_scenario.devices, schedules_by_id=schedules_by_id
    )

    f_orig_peak = float(max(f_orig_tot))
    f_meth_peak = float(max(f_meth_tot))
    f_red_kw = float(f_orig_peak - f_meth_peak)
    f_red_pct = float((f_red_kw / f_orig_peak) * 100.0) if f_orig_peak > 0.0 else 0.0

    a_orig_peak = float(max(a_orig_tot))
    a_meth_peak = float(max(a_meth_tot))
    a_red_kw = float(a_orig_peak - a_meth_peak)
    a_red_pct = float((a_red_kw / a_orig_peak) * 100.0) if a_orig_peak > 0.0 else 0.0

    shifted_kwh = _compute_shifted_kwh(forecast_scenario.devices, schedules_by_id)
    orig_flex_kwh = float(sum(a_orig_flex))
    meth_flex_kwh = float(sum(a_meth_flex))
    energy_preserved = abs(meth_flex_kwh - orig_flex_kwh) <= 1e-4

    return {
        "date": day_cfg.date,
        "day_category": day_cfg.day_category,
        "scenario_level": scenario_level_label,
        "method": method_name,
        "is_deployable": is_deployable,
        "status": status,
        "is_valid_schedule": is_valid and len(violations) == 0,
        "constraint_violations": len(violations),
        "device_count": forecast_scenario.device_count,
        "enabled_devices": forecast_scenario.enabled_device_count,
        "forecast_wape_pct": forecast_wape_pct,
        "forecast_peak_error_kw": forecast_peak_err_kw,
        "forecast_original_peak_kw": f_orig_peak,
        "forecast_method_peak_kw": f_meth_peak,
        "forecast_peak_reduction_kw": f_red_kw,
        "forecast_peak_reduction_pct": f_red_pct,
        "forecast_load_factor": _load_factor(float(np.mean(f_meth_tot)), f_meth_peak),
        "realized_original_peak_kw": a_orig_peak,
        "realized_method_peak_kw": a_meth_peak,
        "realized_peak_reduction_kw": a_red_kw,
        "realized_peak_reduction_pct": a_red_pct,
        "realized_vs_forecast_gap_kw": float(a_red_kw - f_red_kw),
        "realized_load_factor": _load_factor(float(np.mean(a_meth_tot)), a_meth_peak),
        "flexible_kwh": meth_flex_kwh,
        "realized_total_kwh": float(sum(a_meth_tot)),
        "shifted_energy_kwh": shifted_kwh,
        "energy_preserved": energy_preserved,
        "solve_time_seconds": solve_time_s,
    }


def evaluate_forecast_and_realized_case(
    *,
    day_cfg: EvaluationDayConfig,
    scenario_level_label: str,
    forecast: ForecastResponse,
    actual_bg_kw: list[float],
    device_settings: DeviceSettings,
    opt_settings: OptimizationSettings,
    seed: int,
    include_oracle: bool = True,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    """Run Original, Greedy, MILP (strictly on forecast B_pred), and optional Oracle on one case."""
    if len(actual_bg_kw) != 24:
        raise DataValidationError(f"Expected 24 actual hours for {day_cfg.date}")

    # Phase 1: Construct scenarios & deployable schedules STRICTLY using predicted background B_pred
    if scenario_level_label == "limited_flexibility":
        base_low = generate_simulated_devices(
            forecast, device_settings, scenario_level="low", seed_override=seed
        )
        forecast_scenario = build_limited_flexibility_scenario(base_low)
    else:
        lvl: ScenarioLevel = scenario_level_label  # type: ignore[assignment]
        forecast_scenario = generate_simulated_devices(
            forecast, device_settings, scenario_level=lvl, seed_override=seed
        )

    orig_scheds = {d.device_id: list(d.original_schedule) for d in forecast_scenario.devices}
    greedy_res = solve_greedy_schedule(forecast_scenario)
    milp_res = optimize_peak_load(forecast_scenario, opt_settings)

    greedy_scheds = {c.device_id: c.optimized_schedule for c in greedy_res.device_comparisons}
    milp_scheds = (
        {c.device_id: c.optimized_schedule for c in milp_res.device_comparisons}
        if milp_res.is_valid_schedule
        else orig_scheds
    )

    # Phase 2: Score against held-out actual background demand B_actual (no lookahead used above)
    pred_vals = np.array([p.predicted_kw for p in forecast.predictions], dtype=np.float64)
    act_vals = np.array(actual_bg_kw, dtype=np.float64)
    reg = compute_regression_metrics(act_vals, pred_vals)
    wape_val = float(reg["wape_pct"] or 0.0)
    peak_err_kw = float(np.max(pred_vals) - np.max(act_vals))

    rows: list[dict[str, object]] = []
    for m_name, scheds, st, valid, s_time in [
        ("original", orig_scheds, "baseline", True, 0.0),
        (
            "greedy",
            greedy_scheds,
            greedy_res.status,
            greedy_res.is_valid_schedule,
            greedy_res.diagnostics.solve_time_seconds,
        ),
        (
            "milp",
            milp_scheds,
            milp_res.status,
            milp_res.is_valid_schedule,
            milp_res.diagnostics.solve_time_seconds,
        ),
    ]:
        rows.append(
            _evaluate_schedule_on_forecast_and_actual(
                method_name=m_name,
                is_deployable=True,
                day_cfg=day_cfg,
                scenario_level_label=scenario_level_label,
                forecast_scenario=forecast_scenario,
                actual_bg_kw=actual_bg_kw,
                schedules_by_id=scheds,
                status=st,
                is_valid=valid,
                solve_time_s=s_time,
                forecast_wape_pct=wape_val,
                forecast_peak_err_kw=peak_err_kw,
            )
        )

    # Phase 3: Optional non-deployable research Oracle using actual background demand
    if include_oracle:
        _, orig_flex, orig_act_tot = compute_device_profiles_and_totals(
            actual_bg_kw, forecast_scenario.devices
        )
        oracle_scenario = forecast_scenario.model_copy(
            update={
                "scenario_id": f"{forecast_scenario.scenario_id}_oracle",
                "background_demand_kw": actual_bg_kw,
                "original_total_demand_kw": orig_act_tot,
                "background_total_kwh": float(sum(actual_bg_kw)),
                "original_total_kwh": float(sum(orig_act_tot)),
                "background_peak_kw": float(max(actual_bg_kw)),
                "original_peak_kw": float(max(orig_act_tot)),
            }
        )
        oracle_res = optimize_peak_load(oracle_scenario, opt_settings)
        oracle_scheds = (
            {c.device_id: c.optimized_schedule for c in oracle_res.device_comparisons}
            if oracle_res.is_valid_schedule
            else orig_scheds
        )
        rows.append(
            _evaluate_schedule_on_forecast_and_actual(
                method_name="milp_oracle_reference",
                is_deployable=False,
                day_cfg=day_cfg,
                scenario_level_label=scenario_level_label,
                forecast_scenario=forecast_scenario,
                actual_bg_kw=actual_bg_kw,
                schedules_by_id=oracle_scheds,
                status=oracle_res.status,
                is_valid=oracle_res.is_valid_schedule,
                solve_time_s=oracle_res.diagnostics.solve_time_seconds,
                forecast_wape_pct=wape_val,
                forecast_peak_err_kw=peak_err_kw,
            )
        )

    _, _, real_orig = compute_device_profiles_and_totals(actual_bg_kw, forecast_scenario.devices)
    _, _, real_greedy = compute_device_profiles_and_totals(
        actual_bg_kw, forecast_scenario.devices, schedules_by_id=greedy_scheds
    )
    _, _, real_milp = compute_device_profiles_and_totals(
        actual_bg_kw, forecast_scenario.devices, schedules_by_id=milp_scheds
    )
    curve_payload = {
        "date": day_cfg.date,
        "day_category": day_cfg.day_category,
        "scenario_level": scenario_level_label,
        "forecast_wape_pct": wape_val,
        "actual_background_kw": actual_bg_kw,
        "realized_original_kw": real_orig,
        "realized_greedy_kw": real_greedy,
        "realized_milp_kw": real_milp,
    }
    return rows, curve_payload


def _render_eval_report_md(
    *,
    results_df: pd.DataFrame,
    summary_by_method_df: pd.DataFrame,
    summary_by_day_df: pd.DataFrame,
    figure_paths: list[Path],
) -> str:
    dep_milp = results_df[(results_df["is_deployable"]) & (results_df["method"] == "milp")]
    zero_imp = dep_milp[dep_milp["realized_peak_reduction_kw"].abs() <= 1e-4]
    neg_imp = dep_milp[dep_milp["realized_peak_reduction_kw"] < -1e-4]
    eroded = dep_milp[dep_milp["realized_vs_forecast_gap_kw"] < -1.0]

    lines = [
        "# Module 13 — Optimization Evaluation Report (Forecast-Aware vs Realized)",
        "",
        "> [!NOTE]",
        "> All deployable schedules (`greedy`, `milp`) were generated strictly from Module 09 ",
        "> predicted background demand `B_pred[t]` without accessing future actual demand. ",
        "> `milp_oracle_reference` uses future actual demand as a non-deployable research ceiling.",
        "",
        "## 1. Summary by Flexibility Scenario & Method",
        "",
        "| Scenario Level | Method | Deployable | Cases | Mean Expected Red (kW) | "
        "Mean Realized Red (kW) | Mean Shifted (kWh) | Realized LF | Mean Solve (s) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary_by_method_df.to_dict(orient="records"):
        lines.append(
            f"| `{row['scenario_level']}` | `{row['method']}` | `{row['is_deployable']}` | "
            f"{int(row['cases'])} | {row['mean_forecast_peak_reduction_kw']:,.2f} | "
            f"{row['mean_realized_peak_reduction_kw']:,.2f} | "
            f"{row['mean_shifted_energy_kwh']:,.2f} | {row['mean_realized_load_factor']:.4f} | "
            f"{row['mean_solve_time_seconds']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## 2. Forecast Error & Realized Benefit by Held-Out Test Day (High Flexibility)",
            "",
            "| Date | Category | Forecast WAPE (%) | Method | Expected Red (kW) | "
            "Realized Red (kW) | Realized - Expected Gap (kW) |",
            "|---|---|---:|---|---:|---:|---:|",
        ]
    )
    high_or_max = summary_by_day_df.copy()
    for row in high_or_max.to_dict(orient="records"):
        lines.append(
            f"| `{row['date']}` | `{row['day_category']}` | {row['forecast_wape_pct']:.2f}% | "
            f"`{row['method']}` | {row['forecast_peak_reduction_kw']:,.2f} | "
            f"{row['realized_peak_reduction_kw']:,.2f} | "
            f"{row['realized_vs_forecast_gap_kw']:+,.2f} |"
        )

    lines.extend(
        [
            "",
            "## 3. Critical Scientific Findings & Limitations",
            "",
            f"- **Zero-Improvement / Limited-Flexibility Cases (`|realized_red| <= 1e-4 kW`)**: "
            f"{len(zero_imp)} case(s) out of {len(dep_milp)} MILP runs (expected under zero-slack "
            f"`limited_flexibility`, where `shifted_energy_kwh = 0.0`).",
            f"- **Forecast-Error Degraded Benefit (`realized < expected` by >1 kW)**: "
            f"{len(eroded)} case(s) where prediction errors shifted loads suboptimally relative to "
            f"actual background peaks.",
            f"- **Negative Realized Benefit Cases (`realized_red < 0 kW`)**: "
            f"{len(neg_imp)} case(s) where forecast error shifted load "
            "onto the true actual peak hour, worsening realized peak vs original.",
            "- **Energy Conservation & Feasibility**: "
            f"`energy_preserved=True` on `{int(results_df['energy_preserved'].sum())}/"
            f"{len(results_df)}` runs and `constraint_violations=0` on "
            f"`{int((results_df['constraint_violations'] == 0).sum())}/{len(results_df)}` runs.",
            "",
            "## 4. Comparative Figures",
            "",
        ]
    )
    for fig_p in figure_paths:
        lines.append(f"- `{fig_p.as_posix()}`")
    lines.append("")
    return "\n".join(lines)


def run_optimization_evaluation(
    settings: EvaluationSettings | None = None,
    *,
    forecasts_by_date: dict[str, ForecastResponse] | None = None,
) -> EvaluationExperimentResult:
    """Execute full held-out test optimization evaluation across days, levels, and methods."""
    cfg = settings or load_evaluation_settings()
    logger = get_logger("optimization.evaluation")

    if not cfg.input.hourly_parquet.exists():
        raise FileNotFoundError(f"Hourly Parquet not found: {cfg.input.hourly_parquet}")
    hourly_df = pd.read_parquet(cfg.input.hourly_parquet)
    hourly_df["timestamp_start"] = pd.to_datetime(hourly_df["timestamp_start"])
    hourly_df = hourly_df.sort_values("timestamp_start", kind="mergesort").reset_index(drop=True)

    device_settings = load_device_settings(cfg.input.devices_config_yaml)
    opt_settings = load_optimization_settings(cfg.input.optimization_config_yaml)
    engine = (
        None
        if forecasts_by_date is not None
        else ForecastingEngine.from_config(cfg.input.engine_config_yaml)
    )

    all_rows: list[dict[str, object]] = []
    sample_curves: list[dict[str, object]] = []
    fallback_curves: list[dict[str, object]] = []

    for day_cfg in cfg.experiment.evaluation_days:
        origin_ts = pd.Timestamp(day_cfg.date).floor("D")
        actual_slice = hourly_df[
            (hourly_df["timestamp_start"] >= origin_ts)
            & (hourly_df["timestamp_start"] < origin_ts + pd.Timedelta(hours=24))
        ].sort_values("timestamp_start")
        if len(actual_slice) != 24:
            raise DataValidationError(f"Actual hourly slice for {day_cfg.date} lacks 24 rows")
        actual_bg_kw = actual_slice["avg_power_kw"].astype(float).tolist()

        if forecasts_by_date is not None and day_cfg.date in forecasts_by_date:
            forecast = forecasts_by_date[day_cfg.date]
        elif engine is not None:
            forecast = engine.predict_from_dataframe(
                hourly_df,
                forecast_origin=origin_ts,
                execution_mode="historical_replay",
            )
        else:
            raise ProcessingError("No forecasting engine or forecast override available")

        for lvl in cfg.experiment.flexibility_scenarios:
            rows, curve = evaluate_forecast_and_realized_case(
                day_cfg=day_cfg,
                scenario_level_label=lvl,
                forecast=forecast,
                actual_bg_kw=actual_bg_kw,
                device_settings=device_settings,
                opt_settings=opt_settings,
                seed=cfg.experiment.random_seed,
                include_oracle=cfg.experiment.include_oracle_reference,
            )
            all_rows.extend(rows)
            fallback_curves.append(curve)
            if lvl == "high" and day_cfg.day_category in (
                "peak_demand_day",
                "holiday_anomaly_day",
                "forecast_error_day",
            ):
                sample_curves.append(curve)

    results_df = pd.DataFrame.from_records(all_rows)
    if not sample_curves and fallback_curves:
        sample_curves = fallback_curves[:2]

    summary_by_method_df = (
        results_df.groupby(["scenario_level", "method", "is_deployable"], as_index=False)
        .agg(
            cases=("date", "count"),
            mean_forecast_peak_reduction_kw=("forecast_peak_reduction_kw", "mean"),
            mean_realized_peak_reduction_kw=("realized_peak_reduction_kw", "mean"),
            mean_shifted_energy_kwh=("shifted_energy_kwh", "mean"),
            mean_realized_load_factor=("realized_load_factor", "mean"),
            mean_solve_time_seconds=("solve_time_seconds", "mean"),
        )
        .sort_values(["scenario_level", "is_deployable", "method"], ascending=[True, False, True])
        .reset_index(drop=True)
    )

    focus_lvl = (
        "high"
        if "high" in results_df["scenario_level"].unique()
        else str(results_df["scenario_level"].iloc[0])
    )
    summary_by_day_df = results_df[
        (results_df["scenario_level"] == focus_lvl)
        & (results_df["method"].isin(["greedy", "milp", "milp_oracle_reference"]))
    ][
        [
            "date",
            "day_category",
            "forecast_wape_pct",
            "method",
            "forecast_peak_reduction_kw",
            "realized_peak_reduction_kw",
            "realized_vs_forecast_gap_kw",
        ]
    ].reset_index(drop=True)

    cfg.outputs.report_dir.mkdir(parents=True, exist_ok=True)
    results_csv_path = cfg.outputs.report_dir / "experiment_results.csv"
    results_json_path = cfg.outputs.report_dir / "experiment_results.json"
    results_df.to_csv(results_csv_path, index=False)
    results_json_path.write_text(
        json.dumps(results_df.to_dict(orient="records"), indent=2), encoding="utf-8"
    )
    summary_by_method_df.to_csv(
        cfg.outputs.report_dir / "summary_by_method_and_level.csv", index=False
    )
    summary_by_day_df.to_csv(cfg.outputs.report_dir / "summary_by_day.csv", index=False)

    figure_paths = generate_evaluation_charts(
        results_df=results_df,
        sample_curves=sample_curves,
        figures_dir=cfg.outputs.figures_dir,
    )

    report_md_path = cfg.outputs.report_dir / "optimization_evaluation_report.md"
    report_md_path.write_text(
        _render_eval_report_md(
            results_df=results_df,
            summary_by_method_df=summary_by_method_df,
            summary_by_day_df=summary_by_day_df,
            figure_paths=figure_paths,
        ),
        encoding="utf-8",
    )

    logger.info(
        "optimization_evaluation_completed",
        extra={
            "total_records": len(results_df),
            "report_md": report_md_path.as_posix(),
            "figure_count": len(figure_paths),
        },
    )

    return EvaluationExperimentResult(
        results_df=results_df,
        summary_by_method_df=summary_by_method_df,
        summary_by_day_df=summary_by_day_df,
        results_csv_path=results_csv_path,
        results_json_path=results_json_path,
        report_md_path=report_md_path,
        figure_paths=figure_paths,
    )
