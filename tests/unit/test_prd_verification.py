"""PRD verification tests: exact MILP test (Test D), exhaustive optimality, and fleet checks."""

from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from backend.config import load_api_settings
from backend.services import GridSmartBackendService

from gridsmart.forecasting.schemas import ForecastPoint, ForecastResponse
from gridsmart.optimization.device_schemas import (
    DeviceType,
    FlexibleDevice,
    FlexibleLoadScenario,
)
from gridsmart.optimization.device_simulator import (
    compute_device_profiles_and_totals,
    generate_simulated_devices,
)
from gridsmart.optimization.milp_optimizer import optimize_peak_load


def _make_device(
    *,
    device_id: str,
    device_type: DeviceType,
    rated_power_kw: float,
    required_duration_hours: int,
    allowed_intervals: list[int],
    interruptible: bool,
    original_schedule: list[int],
) -> FlexibleDevice:
    earliest_step = allowed_intervals[0]
    deadline_step = allowed_intervals[-1] + 1
    base = datetime(2014, 7, 24, 0, 0, tzinfo=UTC)
    return FlexibleDevice(
        device_id=device_id,
        device_type=device_type,
        rated_power_kw=rated_power_kw,
        required_energy_kwh=rated_power_kw * required_duration_hours,
        required_duration_hours=required_duration_hours,
        earliest_start_time=base + timedelta(hours=earliest_step),
        completion_deadline=base + timedelta(hours=deadline_step),
        earliest_step=earliest_step,
        deadline_step=deadline_step,
        allowed_intervals=allowed_intervals,
        interruptible=interruptible,
        is_overnight_window=False,
        original_schedule=original_schedule,
        enabled=True,
    )


def _build_scenario(
    *,
    scenario_id: str,
    background_24h: list[float],
    devices: list[FlexibleDevice],
) -> FlexibleLoadScenario:
    timestamps = [datetime(2014, 7, 24, h, 0, tzinfo=UTC) for h in range(24)]
    profiles, flex_totals, combined_totals = compute_device_profiles_and_totals(
        background_24h, devices
    )
    return FlexibleLoadScenario(
        scenario_id=scenario_id,
        run_id=f"run_{scenario_id}",
        dataset_id="uci_test",
        model_version="test_v1",
        scenario_level="medium",
        random_seed=42,
        forecast_origin=timestamps[0],
        horizon_hours=24,
        timestamps=timestamps,
        is_simulated_devices=True,
        modeling_assumptions="Test constant-power hourly MILP scenario.",
        device_count=len(devices),
        enabled_device_count=sum(1 for d in devices if d.enabled),
        devices=devices,
        device_profiles=profiles,
        background_demand_kw=background_24h,
        flexible_demand_kw=flex_totals,
        original_total_demand_kw=combined_totals,
        background_total_kwh=float(sum(background_24h)),
        flexible_total_kwh=float(sum(flex_totals)),
        original_total_kwh=float(sum(combined_totals)),
        background_peak_kw=float(max(background_24h)),
        original_peak_kw=float(max(combined_totals)),
    )


@pytest.mark.unit
def test_milp_exact_known_benchmark_test_d() -> None:
    """Test D: [350, 420, 450, 300, 220] kW background + 10x7kW EV chargers."""
    background_24h = [350.0, 420.0, 450.0, 300.0, 220.0] + [0.0] * 19
    orig_sched = [0] * 24
    orig_sched[2] = 1
    devices = [
        _make_device(
            device_id=f"ev_charger_{i:02d}",
            device_type="ev_charger",
            rated_power_kw=7.0,
            required_duration_hours=1,
            allowed_intervals=[2, 3, 4],
            interruptible=False,
            original_schedule=list(orig_sched),
        )
        for i in range(10)
    ]

    scenario = _build_scenario(
        scenario_id="test_d_exact",
        background_24h=background_24h,
        devices=devices,
    )
    result = optimize_peak_load(scenario)

    assert result.status == "optimal"
    assert result.is_valid_schedule is True
    assert result.original_peak_kw == pytest.approx(520.0)
    assert result.optimized_peak_kw == pytest.approx(450.0)
    assert result.peak_reduction_kw == pytest.approx(70.0)
    assert result.peak_reduction_pct == pytest.approx(70.0 / 520.0 * 100.0, rel=1e-4)
    assert result.optimized_total_kwh == pytest.approx(1810.0)
    assert result.flexible_energy_preserved is True


@pytest.mark.unit
def test_milp_matches_exhaustive_brute_force_global_optimum() -> None:
    """Verify MILP achieves exact global minimum peak against exhaustive enumeration."""
    bg_5h = [120.0, 200.0, 180.0, 110.0, 90.0]
    bg_24h = bg_5h + [0.0] * 19

    devices = [
        _make_device(
            device_id="dev_a",
            device_type="washing_machine",
            rated_power_kw=40.0,
            required_duration_hours=2,
            allowed_intervals=[0, 1, 2, 3],
            interruptible=False,
            original_schedule=[0, 1, 1, 0, 0] + [0] * 19,
        ),
        _make_device(
            device_id="dev_b",
            device_type="water_heater",
            rated_power_kw=30.0,
            required_duration_hours=2,
            allowed_intervals=[0, 1, 2, 3, 4],
            interruptible=True,
            original_schedule=[0, 1, 1, 0, 0] + [0] * 19,
        ),
        _make_device(
            device_id="dev_c",
            device_type="ev_charger",
            rated_power_kw=50.0,
            required_duration_hours=1,
            allowed_intervals=[1, 2, 3, 4],
            interruptible=False,
            original_schedule=[0, 1, 0, 0, 0] + [0] * 19,
        ),
    ]

    valid_a = [[1, 1, 0, 0, 0], [0, 1, 1, 0, 0], [0, 0, 1, 1, 0]]
    valid_b = []
    for combo in itertools.combinations(range(5), 2):
        vec = [0] * 5
        for idx in combo:
            vec[idx] = 1
        valid_b.append(vec)
    valid_c = [[0, 1, 0, 0, 0], [0, 0, 1, 0, 0], [0, 0, 0, 1, 0], [0, 0, 0, 0, 1]]

    brute_best_peak = float("inf")
    for sa, sb, sc in itertools.product(valid_a, valid_b, valid_c):
        totals = [bg_5h[t] + 40.0 * sa[t] + 30.0 * sb[t] + 50.0 * sc[t] for t in range(5)]
        brute_best_peak = min(brute_best_peak, max(totals))

    scenario = _build_scenario(
        scenario_id="brute_force_check",
        background_24h=bg_24h,
        devices=devices,
    )
    res = optimize_peak_load(scenario)

    assert res.status == "optimal"
    assert res.is_valid_schedule is True
    assert res.optimized_peak_kw == pytest.approx(brute_best_peak)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("level", "expected_pct"),
    [("low", 5.0), ("medium", 10.0), ("high", 18.0)],
)
def test_community_fleets_achieve_meaningful_peak_reduction(
    level: str, expected_pct: float
) -> None:
    """Community-scale aggregated fleets produce meaningful peak shaving with 0 violations."""
    forecast_kw = [
        210_000.0 if h < 7 else 260_000.0 if h < 17 else 368_000.0 if h < 21 else 240_000.0
        for h in range(24)
    ]
    origin = datetime(2014, 7, 24, 0, 0, tzinfo=UTC)
    preds = [
        ForecastPoint(
            horizon_step=h + 1,
            timestamp_start=datetime(2014, 7, 24, h, 0, tzinfo=UTC),
            predicted_kw=forecast_kw[h],
            predicted_kwh=forecast_kw[h],
        )
        for h in range(24)
    ]
    forecast = ForecastResponse(
        run_id=f"fc_fleet_{level}",
        dataset_id="uci_311",
        model_version="xgb_v1",
        model_family="xgboost",
        forecast_strategy="recursive",
        feature_version="v1",
        execution_mode="historical_replay",
        forecast_origin=origin,
        horizon_hours=24,
        history_start=datetime(2014, 7, 10, 0, 0, tzinfo=UTC),
        history_end=datetime(2014, 7, 23, 23, 0, tzinfo=UTC),
        history_rows_used=336,
        uncertainty_method="empirical_residual",
        summary_peak_kw=max(forecast_kw),
        summary_total_kwh=sum(forecast_kw),
        predictions=preds,
    )

    scenario = generate_simulated_devices(
        forecast,
        scenario_level=level,  # type: ignore[arg-type]
        fleet_mode="community_fleets",
    )
    fleet_rated_kw = sum(d.rated_power_kw for d in scenario.devices if d.enabled)
    assert fleet_rated_kw / max(forecast_kw) * 100.0 == pytest.approx(expected_pct, rel=0.15)

    res = optimize_peak_load(scenario)
    assert res.status == "optimal"
    assert res.is_valid_schedule is True
    assert res.flexible_energy_preserved is True
    assert (res.peak_reduction_pct or 0.0) > 1.0


@pytest.mark.unit
def test_test_predictions_metrics_match_held_out_report() -> None:
    """Verify Test B: test_predictions.csv recalculation matches test_model_comparison.csv."""
    import pandas as pd

    settings = load_api_settings()
    dummy_repo: Any = None
    service = GridSmartBackendService(
        settings=settings,
        repository=dummy_repo,
        forecasting_engine=None,
    )
    preds = service.get_test_predictions(window="all")
    assert preds.total_points > 0
    assert len(preds.points) == preds.total_points

    cmp_df = pd.read_csv(settings.paths.reports_root / "tuning" / "test_model_comparison.csv")
    row = cmp_df.loc[cmp_df["model_name"] == preds.model_name].iloc[0]

    total_actual = sum(float(p["actual_kw"]) for p in preds.points)
    total_abs_err = sum(float(p["abs_error_kw"]) for p in preds.points)
    wape_pct = (total_abs_err / total_actual) * 100.0
    mae_kw = total_abs_err / len(preds.points)
    assert wape_pct == pytest.approx(float(row["wape_pct"]), abs=0.05)
    assert mae_kw == pytest.approx(float(row["mae_kw"]), abs=60.0)
