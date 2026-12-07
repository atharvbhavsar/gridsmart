"""Automated tests for Module 13 greedy baseline, forecast-vs-realized evaluation, and leakage."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from scripts.evaluate_optimization import main as eval_cli_main

from gridsmart.exceptions import ConfigurationError
from gridsmart.forecasting.schemas import ForecastPoint, ForecastResponse
from gridsmart.optimization.device_config import load_device_settings
from gridsmart.optimization.device_schemas import FlexibleDevice, FlexibleLoadScenario
from gridsmart.optimization.device_simulator import compute_device_profiles_and_totals
from gridsmart.optimization.eval_config import (
    EvaluationDayConfig,
    EvaluationSettings,
    ExperimentConfig,
    load_evaluation_settings,
)
from gridsmart.optimization.evaluation import (
    build_limited_flexibility_scenario,
    evaluate_forecast_and_realized_case,
    run_optimization_evaluation,
)
from gridsmart.optimization.greedy import solve_greedy_schedule
from gridsmart.optimization.milp_config import load_optimization_settings


def _make_forecast_from_bg(bg: list[float], origin_str: str = "2014-07-22") -> ForecastResponse:
    origin = datetime.strptime(origin_str, "%Y-%m-%d")
    pts = [
        ForecastPoint(
            horizon_step=h + 1,
            timestamp_start=origin + timedelta(hours=h),
            predicted_kw=float(bg[h]),
            predicted_kwh=float(bg[h]),
        )
        for h in range(24)
    ]
    return ForecastResponse(
        run_id=f"run-{origin_str}",
        dataset_id="uci_eld_2012_2014_community_v1",
        model_version="xgb_lr05_d4_n400_sub85_l1",
        model_family="xgboost",
        forecast_strategy="recursive",
        feature_version="1.0.0",
        execution_mode="historical_replay",
        forecast_origin=origin,
        horizon_hours=24,
        history_start=origin - timedelta(days=7),
        history_end=origin - timedelta(hours=1),
        history_rows_used=168,
        uncertainty_method="not_included_no_validated_intervals",
        summary_peak_kw=max(bg),
        summary_total_kwh=sum(bg),
        predictions=pts,
    )


def _make_custom_scenario(bg: list[float]) -> FlexibleLoadScenario:
    origin = datetime(2014, 7, 22, 0, 0, 0)
    ts = [origin + timedelta(hours=h) for h in range(24)]
    s_on = [0] * 24
    s_on[10], s_on[11] = 1, 1
    ev = FlexibleDevice(
        device_id="ev_eval",
        device_type="ev_charger",
        rated_power_kw=50.0,
        required_energy_kwh=100.0,
        required_duration_hours=2,
        earliest_start_time=ts[0],
        completion_deadline=ts[23] + timedelta(hours=1),
        earliest_step=0,
        deadline_step=24,
        allowed_intervals=[4, 5, 10, 11],
        interruptible=True,
        original_schedule=s_on,
        enabled=True,
    )
    profs, flex, tot = compute_device_profiles_and_totals(bg, [ev])
    return FlexibleLoadScenario(
        scenario_id="scen-eval",
        run_id="run-eval",
        dataset_id="ds",
        model_version="m1",
        scenario_level="low",
        random_seed=42,
        forecast_origin=origin,
        horizon_hours=24,
        timestamps=ts,
        modeling_assumptions="Constant power v1",
        device_count=1,
        enabled_device_count=1,
        devices=[ev],
        device_profiles=profs,
        background_demand_kw=bg,
        flexible_demand_kw=flex,
        original_total_demand_kw=tot,
        background_total_kwh=sum(bg),
        flexible_total_kwh=sum(flex),
        original_total_kwh=sum(tot),
        background_peak_kw=max(bg),
        original_peak_kw=max(tot),
    )


@pytest.mark.unit
def test_load_evaluation_settings_and_greedy_baseline(tmp_path: Path) -> None:
    cfg = load_evaluation_settings(Path("configs/evaluation.yaml"))
    assert len(cfg.experiment.evaluation_days) == 6
    assert cfg.experiment.include_oracle_reference is True

    with pytest.raises(ConfigurationError):
        load_evaluation_settings(tmp_path / "missing_eval.yaml")

    bg = [100.0] * 10 + [200.0, 200.0] + [100.0] * 12
    scen = _make_custom_scenario(bg)
    g1 = solve_greedy_schedule(scen)
    g2 = solve_greedy_schedule(scen)

    assert g1.is_valid_schedule is True
    assert g1.flexible_energy_preserved is True
    assert g1.optimized_peak_kw == pytest.approx(200.0)
    assert g1.peak_reduction_kw == pytest.approx(50.0)
    assert g1.device_comparisons == g2.device_comparisons

    # Tight hard cap below background peak causes infeasible status
    g_inf = solve_greedy_schedule(scen, hard_capacity_kw=150.0)
    assert g_inf.status == "infeasible"
    assert g_inf.is_valid_schedule is False


@pytest.mark.unit
def test_deployable_schedules_isolated_from_actuals_and_negative_realized_case() -> None:
    """Verify deployable schedules use B_pred ONLY and report negative realized benefit honestly."""
    dev_cfg = load_device_settings(Path("configs/devices.yaml"))
    opt_cfg = load_optimization_settings(Path("configs/optimization.yaml"))

    # Forecast expects high demand at hours 10..15 and trough overnight 0..6
    bg_pred = [120000.0] * 24
    for h in range(10, 16):
        bg_pred[h] = 280000.0
    forecast = _make_forecast_from_bg(bg_pred, "2014-07-22")

    # Actual demand A matches diurnal shape; Actual B spikes unexpectedly at shifted load hour
    bg_actual_a = list(bg_pred)

    day_cfg = EvaluationDayConfig(date="2014-07-22", day_category="test_day")
    rows_a, curve_a = evaluate_forecast_and_realized_case(
        day_cfg=day_cfg,
        scenario_level_label="low",
        forecast=forecast,
        actual_bg_kw=bg_actual_a,
        device_settings=dev_cfg,
        opt_settings=opt_cfg,
        seed=42,
        include_oracle=True,
    )
    diff_flex = [
        float(m) - float(o)
        for m, o in zip(curve_a["realized_milp_kw"], curve_a["realized_original_kw"], strict=True)
    ]
    h_added = max(range(24), key=lambda h: diff_flex[h])
    assert diff_flex[h_added] > 0.0
    bg_actual_b = [120000.0] * 24
    bg_actual_b[h_added] = 275000.0

    rows_b, _ = evaluate_forecast_and_realized_case(
        day_cfg=day_cfg,
        scenario_level_label="low",
        forecast=forecast,
        actual_bg_kw=bg_actual_b,
        device_settings=dev_cfg,
        opt_settings=opt_cfg,
        seed=42,
        include_oracle=True,
    )

    by_m_a = {r["method"]: r for r in rows_a}
    by_m_b = {r["method"]: r for r in rows_b}

    # Deployable schedules (greedy, milp) must produce identical forecast peaks and shifted energy
    # even when actual future demand changes completely!
    for m_name in ("greedy", "milp"):
        assert by_m_a[m_name]["is_deployable"] is True
        assert by_m_a[m_name]["forecast_method_peak_kw"] == pytest.approx(
            by_m_b[m_name]["forecast_method_peak_kw"]
        )
        assert by_m_a[m_name]["shifted_energy_kwh"] == pytest.approx(
            by_m_b[m_name]["shifted_energy_kwh"]
        )
        assert by_m_a[m_name]["energy_preserved"] is True
        assert by_m_a[m_name]["constraint_violations"] == 0

    assert by_m_a["milp_oracle_reference"]["is_deployable"] is False

    # Case B: forecast shifted overnight load onto actual unexpected hour 2 spike, so realized
    # peak reduction is smaller/negative compared to optimistic forecast reduction
    assert by_m_b["milp"]["realized_vs_forecast_gap_kw"] < 0.0
    assert by_m_b["milp"]["realized_peak_reduction_kw"] < 0.0


@pytest.mark.unit
def test_limited_flexibility_zero_improvement_and_e2e_runner(tmp_path: Path) -> None:
    # Synthetic 2-day hourly dataset
    hours = 48
    ts = pd.date_range("2014-07-22 00:00:00", periods=hours, freq="1h")
    bg_vals = [
        200000.0 - 60000.0 * math.cos(2.0 * math.pi * (h % 24 - 3) / 24.0) for h in range(hours)
    ]
    h_df = pd.DataFrame({"timestamp_start": ts, "avg_power_kw": bg_vals})
    h_path = tmp_path / "hourly.parquet"
    h_df.to_parquet(h_path, index=False)

    f1 = _make_forecast_from_bg(bg_vals[:24], "2014-07-22")
    # Perturbed forecast on day 2 so day 2 demonstrates forecast error
    f2 = _make_forecast_from_bg([v * 0.9 for v in bg_vals[24:48]], "2014-07-23")

    cfg = EvaluationSettings(
        experiment=ExperimentConfig(
            random_seed=42,
            include_oracle_reference=True,
            evaluation_days=[
                EvaluationDayConfig(date="2014-07-22", day_category="normal"),
                EvaluationDayConfig(date="2014-07-23", day_category="forecast_error_day"),
            ],
            flexibility_scenarios=["low", "limited_flexibility"],
        )
    )
    cfg.input.hourly_parquet = h_path
    cfg.outputs.report_dir = tmp_path / "eval_out"
    cfg.outputs.figures_dir = tmp_path / "eval_out" / "figures"
    cfg.outputs.log_file = tmp_path / "logs" / "eval.jsonl"

    res = run_optimization_evaluation(cfg, forecasts_by_date={"2014-07-22": f1, "2014-07-23": f2})

    # 2 days * 2 tiers * 4 methods = 16 rows
    assert len(res.results_df) == 16
    assert res.results_df["energy_preserved"].all()
    assert (res.results_df["constraint_violations"] == 0).all()

    # Verify limited_flexibility produces exact 0.0 peak reduction & 0.0 shifted energy
    lim_milp = res.results_df[
        (res.results_df["scenario_level"] == "limited_flexibility")
        & (res.results_df["method"] == "milp")
    ]
    assert (lim_milp["realized_peak_reduction_kw"].abs() <= 1e-6).all()
    assert (lim_milp["shifted_energy_kwh"].abs() <= 1e-6).all()

    assert res.results_csv_path.exists()
    assert res.results_json_path.exists()
    assert res.report_md_path.exists()
    assert len(res.figure_paths) == 4
    assert all(p.exists() and p.stat().st_size > 0 for p in res.figure_paths)
    assert len(json.loads(res.results_json_path.read_text(encoding="utf-8"))) == 16

    # Direct check of build_limited_flexibility_scenario
    scen = _make_custom_scenario(bg_vals[:24])
    locked = build_limited_flexibility_scenario(scen)
    assert locked.devices[0].allowed_intervals == [10, 11]

    # CLI missing config test
    assert eval_cli_main(["--config", str(tmp_path / "missing_eval.yaml")]) == 1
