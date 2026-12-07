"""Deterministic greedy scheduling baseline minimizing running hourly peak impact."""

from __future__ import annotations

import time
import uuid

from gridsmart.exceptions import ProcessingError
from gridsmart.optimization.device_schemas import FlexibleLoadScenario
from gridsmart.optimization.device_simulator import compute_device_profiles_and_totals
from gridsmart.optimization.milp_optimizer import validate_optimized_schedule
from gridsmart.optimization.milp_schemas import (
    DeviceScheduleComparison,
    OptimizationResult,
    SolverDiagnostics,
)

_GREEDY_ASSUMPTIONS = (
    "Deterministic greedy valley-filling baseline sorted by descending energy/power burden; "
    "uses predicted/configured background load B[t] only without solver lookahead optimization."
)


def _first_active_step(schedule: list[int]) -> int | None:
    ones = [idx for idx, val in enumerate(schedule) if val == 1]
    return ones[0] if ones else None


def solve_greedy_schedule(
    scenario: FlexibleLoadScenario,
    *,
    hard_capacity_kw: float | None = None,
    tolerance_kw: float = 1e-3,
) -> OptimizationResult:
    """Schedule enabled flexible devices greedily to flatten running peak load."""
    t0 = time.perf_counter()
    horizon = scenario.horizon_hours
    running_kw = list(scenario.background_demand_kw)
    schedules: dict[str, list[int]] = {}

    enabled_devices = [d for d in scenario.devices if d.enabled]
    disabled_devices = [d for d in scenario.devices if not d.enabled]
    for dev in disabled_devices:
        schedules[dev.device_id] = [0] * horizon

    # Deterministic priority: largest energy, largest power, narrowest window, device_id
    ordered_devices = sorted(
        enabled_devices,
        key=lambda d: (
            -d.required_energy_kwh,
            -d.rated_power_kw,
            len(d.allowed_intervals),
            d.device_id,
        ),
    )

    infeasible_msg: str | None = None
    for dev in ordered_devices:
        sched = [0] * horizon
        dur = dev.required_duration_hours
        allowed_set = set(dev.allowed_intervals)

        if len(dev.allowed_intervals) < dur:
            infeasible_msg = (
                f"Device {dev.device_id} lacks enough allowed slots ({len(dev.allowed_intervals)}) "
                f"for duration {dur}"
            )
            break

        if dev.interruptible:
            ranked_slots = sorted(dev.allowed_intervals, key=lambda h: (running_kw[h], h))
            chosen = ranked_slots[:dur]
            for h in chosen:
                sched[h] = 1
                running_kw[h] += dev.rated_power_kw
        else:
            valid_starts = [
                s
                for s in dev.allowed_intervals
                if (s + dur) <= dev.deadline_step
                and (s + dur) <= horizon
                and all((s + d) in allowed_set for d in range(dur))
            ]
            if not valid_starts:
                infeasible_msg = (
                    f"Non-interruptible device {dev.device_id} has no contiguous window of {dur}h"
                )
                break
            orig_start = _first_active_step(dev.original_schedule) or dev.earliest_step
            best_start = min(
                valid_starts,
                key=lambda s: (
                    max(running_kw[s + d] + dev.rated_power_kw for d in range(dur)),
                    sum(running_kw[s + d] for d in range(dur)),
                    abs(s - orig_start),
                    s,
                ),
            )
            for d in range(dur):
                h = best_start + d
                sched[h] = 1
                running_kw[h] += dev.rated_power_kw

        schedules[dev.device_id] = sched

    solve_s = time.perf_counter() - t0
    opt_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_DNS,
            f"greedy|{scenario.scenario_id}|{hard_capacity_kw}",
        )
    )

    if infeasible_msg is not None:
        diag = SolverDiagnostics(
            solver_name="GreedyBaseline",
            status="infeasible",
            raw_lp_status=-1,
            raw_lp_status_label="Infeasible",
            raw_solution_status=-1,
            raw_solution_status_label="No Solution Exists",
            solve_time_seconds=round(solve_s, 4),
            binary_variable_count=0,
            constraint_count=0,
            time_limit_seconds=30.0,
            hard_capacity_kw=hard_capacity_kw,
            validation_passed=False,
            message=infeasible_msg,
        )
        return OptimizationResult(
            optimization_id=opt_id,
            scenario_id=scenario.scenario_id,
            run_id=scenario.run_id,
            dataset_id=scenario.dataset_id,
            scenario_level=scenario.scenario_level,
            forecast_origin=scenario.forecast_origin,
            horizon_hours=horizon,
            timestamps=scenario.timestamps,
            status="infeasible",
            is_valid_schedule=False,
            diagnostics=diag,
            formulation_assumptions=_GREEDY_ASSUMPTIONS,
            background_demand_kw=scenario.background_demand_kw,
            original_flexible_kw=scenario.flexible_demand_kw,
            original_total_kw=scenario.original_total_demand_kw,
            original_peak_kw=scenario.original_peak_kw,
            background_total_kwh=scenario.background_total_kwh,
            original_total_kwh=scenario.original_total_kwh,
            flexible_energy_preserved=False,
        )

    violations = validate_optimized_schedule(
        scenario,
        schedules_by_id=schedules,
        solver_demand_kw=running_kw,
        hard_capacity_kw=hard_capacity_kw,
        tolerance_kw=tolerance_kw,
    )
    if (
        violations
        and hard_capacity_kw is not None
        and all("exceeds hard limit" in v for v in violations)
    ):
        diag = SolverDiagnostics(
            solver_name="GreedyBaseline",
            status="infeasible",
            raw_lp_status=-1,
            raw_lp_status_label="Infeasible",
            raw_solution_status=-1,
            raw_solution_status_label="Hard Capacity Violated",
            solve_time_seconds=round(solve_s, 4),
            binary_variable_count=0,
            constraint_count=0,
            time_limit_seconds=30.0,
            hard_capacity_kw=hard_capacity_kw,
            validation_passed=False,
            message="; ".join(violations),
        )
        return OptimizationResult(
            optimization_id=opt_id,
            scenario_id=scenario.scenario_id,
            run_id=scenario.run_id,
            dataset_id=scenario.dataset_id,
            scenario_level=scenario.scenario_level,
            forecast_origin=scenario.forecast_origin,
            horizon_hours=horizon,
            timestamps=scenario.timestamps,
            status="infeasible",
            is_valid_schedule=False,
            diagnostics=diag,
            formulation_assumptions=_GREEDY_ASSUMPTIONS,
            background_demand_kw=scenario.background_demand_kw,
            original_flexible_kw=scenario.flexible_demand_kw,
            original_total_kw=scenario.original_total_demand_kw,
            original_peak_kw=scenario.original_peak_kw,
            background_total_kwh=scenario.background_total_kwh,
            original_total_kwh=scenario.original_total_kwh,
            flexible_energy_preserved=False,
        )
    if violations:
        raise ProcessingError(
            f"Greedy baseline schedule failed validation: {'; '.join(violations)}"
        )

    opt_profiles, opt_flex_kw, opt_total_kw = compute_device_profiles_and_totals(
        scenario.background_demand_kw, scenario.devices, schedules_by_id=schedules
    )
    opt_peak_kw = float(max(opt_total_kw))
    opt_total_kwh = float(sum(opt_total_kw))
    energy_preserved = abs(sum(opt_flex_kw) - scenario.flexible_total_kwh) <= 1e-4
    peak_reduction_kw = float(scenario.original_peak_kw - opt_peak_kw)
    peak_reduction_pct = (
        float((peak_reduction_kw / scenario.original_peak_kw) * 100.0)
        if scenario.original_peak_kw > 0.0
        else 0.0
    )

    comparisons = [
        DeviceScheduleComparison(
            device_id=dev.device_id,
            device_type=dev.device_type,
            enabled=dev.enabled,
            interruptible=dev.interruptible,
            rated_power_kw=dev.rated_power_kw,
            required_energy_kwh=dev.required_energy_kwh,
            original_schedule=dev.original_schedule,
            optimized_schedule=schedules[dev.device_id],
            original_start_step=_first_active_step(dev.original_schedule),
            optimized_start_step=_first_active_step(schedules[dev.device_id]),
            start_shift_hours=(
                (_first_active_step(schedules[dev.device_id]) or 0)
                - (_first_active_step(dev.original_schedule) or 0)
                if dev.enabled
                else 0
            ),
            delivered_energy_kwh=prof.total_kwh,
        )
        for dev, prof in zip(scenario.devices, opt_profiles, strict=True)
    ]

    diag = SolverDiagnostics(
        solver_name="GreedyBaseline",
        status="feasible",
        raw_lp_status=1,
        raw_lp_status_label="Heuristic Complete",
        raw_solution_status=2,
        raw_solution_status_label="Feasible Heuristic Solution",
        solve_time_seconds=round(solve_s, 4),
        binary_variable_count=0,
        constraint_count=0,
        time_limit_seconds=30.0,
        hard_capacity_kw=hard_capacity_kw,
        validation_passed=True,
        message=(
            f"Greedy baseline reduced peak from {scenario.original_peak_kw:,.2f} kW to "
            f"{opt_peak_kw:,.2f} kW (-{peak_reduction_kw:,.2f} kW)."
        ),
    )

    return OptimizationResult(
        optimization_id=opt_id,
        scenario_id=scenario.scenario_id,
        run_id=scenario.run_id,
        dataset_id=scenario.dataset_id,
        scenario_level=scenario.scenario_level,
        forecast_origin=scenario.forecast_origin,
        horizon_hours=horizon,
        timestamps=scenario.timestamps,
        status="feasible",
        is_valid_schedule=True,
        diagnostics=diag,
        formulation_assumptions=_GREEDY_ASSUMPTIONS,
        background_demand_kw=scenario.background_demand_kw,
        original_flexible_kw=scenario.flexible_demand_kw,
        original_total_kw=scenario.original_total_demand_kw,
        optimized_flexible_kw=opt_flex_kw,
        optimized_total_kw=opt_total_kw,
        original_peak_kw=scenario.original_peak_kw,
        optimized_peak_kw=opt_peak_kw,
        peak_reduction_kw=peak_reduction_kw,
        peak_reduction_pct=peak_reduction_pct,
        background_total_kwh=scenario.background_total_kwh,
        original_total_kwh=scenario.original_total_kwh,
        optimized_total_kwh=opt_total_kwh,
        flexible_energy_preserved=energy_preserved,
        device_comparisons=comparisons,
        optimized_device_profiles=opt_profiles,
    )
