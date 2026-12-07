"""PuLP + HiGHS Mixed Integer Linear Programming peak load minimization engine."""

from __future__ import annotations

import time
import uuid

import pulp

from gridsmart.exceptions import ConfigurationError, DataValidationError, ProcessingError
from gridsmart.logging import get_logger
from gridsmart.optimization.device_schemas import (
    FlexibleDevice,
    FlexibleLoadScenario,
    is_contiguous_active_run,
)
from gridsmart.optimization.device_simulator import compute_device_profiles_and_totals
from gridsmart.optimization.milp_config import (
    OptimizationSettings,
    SolverConfig,
    load_optimization_settings,
)
from gridsmart.optimization.milp_schemas import (
    DeviceScheduleComparison,
    OptimizationResult,
    OptimizationStatus,
    SolverDiagnostics,
)

logger = get_logger("optimization.milp")

_FORMULATION_ASSUMPTIONS = (
    "Hourly constant rated_power_kw per active interval; discrete 1h scheduling grid; "
    "deterministic forecast background load B[t]; non-interruptible devices enforced via "
    "binary start-time variables; lexicographic secondary minimization of start deviation "
    "applied strictly within peak optimality tolerance."
)


def verify_solver_available(cfg: SolverConfig) -> pulp.HiGHS:
    """Verify HiGHS MILP solver availability and construct configured solver instance."""
    solver = pulp.HiGHS(
        mip=True,
        msg=cfg.msg,
        gapRel=cfg.mip_rel_gap,
        threads=cfg.threads,
        timeLimit=cfg.time_limit_seconds,
        random_seed=cfg.random_seed,
    )
    if not solver.available():
        raise ConfigurationError("Configured MILP solver 'HiGHS' is not available")
    return solver


def _map_solver_status(
    lp_status: int,
    sol_status: int,
    elapsed_s: float,
    time_limit_s: float,
) -> OptimizationStatus:
    if lp_status == pulp.LpStatusOptimal and sol_status == pulp.LpSolutionOptimal:
        return "optimal"
    if lp_status == pulp.LpStatusInfeasible or sol_status == pulp.LpSolutionInfeasible:
        return "infeasible"
    if lp_status == pulp.LpStatusUnbounded or sol_status == pulp.LpSolutionUnbounded:
        return "unbounded"
    if sol_status == pulp.LpSolutionIntegerFeasible:
        return "feasible"
    if sol_status == pulp.LpSolutionNoSolutionFound and (
        lp_status == pulp.LpStatusNotSolved or elapsed_s >= time_limit_s * 0.9
    ):
        return "timeout"
    return "error"


def _resolve_device_windows(
    dev: FlexibleDevice,
    *,
    horizon_hours: int,
    beyond_horizon_policy: str,
) -> tuple[list[int], list[int]]:
    """Validate hourly energy/duration compatibility and resolve allowed slots & starts."""
    expected_kwh = dev.rated_power_kw * float(dev.required_duration_hours)
    if abs(dev.required_energy_kwh - expected_kwh) > 1e-6:
        raise DataValidationError(
            f"Device {dev.device_id} required_energy_kwh ({dev.required_energy_kwh}) is "
            f"incompatible with rated_power_kw * duration ({expected_kwh}) under hourly grid"
        )

    if not dev.enabled:
        return [], []

    in_bounds = [t for t in dev.allowed_intervals if 0 <= t < horizon_hours]
    if dev.deadline_step > horizon_hours or len(in_bounds) != len(dev.allowed_intervals):
        if beyond_horizon_policy == "reject":
            raise DataValidationError(
                f"Device {dev.device_id} window/deadline extends beyond {horizon_hours}h horizon "
                "(beyond_horizon_policy='reject')"
            )
        allowed = in_bounds
    else:
        allowed = list(dev.allowed_intervals)

    if len(allowed) < dev.required_duration_hours:
        return allowed, []

    if dev.interruptible:
        return allowed, []

    allowed_set = set(allowed)
    dur = dev.required_duration_hours
    valid_starts = [
        s
        for s in allowed
        if (s + dur) <= horizon_hours and all((s + d) in allowed_set for d in range(dur))
    ]
    return allowed, valid_starts


def validate_optimized_schedule(
    scenario: FlexibleLoadScenario,
    *,
    schedules_by_id: dict[str, list[int]],
    solver_demand_kw: list[float],
    hard_capacity_kw: float | None,
    tolerance_kw: float = 1e-3,
) -> list[str]:
    """Independently verify all operational, energy, demand, and capacity constraints."""
    violations: list[str] = []
    if len(solver_demand_kw) != scenario.horizon_hours:
        violations.append(f"Expected {scenario.horizon_hours} hourly demand values")
        return violations

    for dev in scenario.devices:
        sched = schedules_by_id.get(dev.device_id)
        if sched is None or len(sched) != scenario.horizon_hours:
            violations.append(f"Device {dev.device_id} missing 24h schedule")
            continue
        if any(v not in (0, 1) for v in sched):
            violations.append(f"Device {dev.device_id} contains non-binary schedule values")
            continue

        active_steps = [t for t, v in enumerate(sched) if v == 1]
        if not dev.enabled:
            if active_steps:
                violations.append(
                    f"Disabled device {dev.device_id} was scheduled at {active_steps}"
                )
            continue

        if len(active_steps) != dev.required_duration_hours:
            violations.append(
                f"Device {dev.device_id} active duration {len(active_steps)} != "
                f"{dev.required_duration_hours}"
            )
        allowed_set = set(dev.allowed_intervals)
        if not set(active_steps).issubset(allowed_set):
            violations.append(
                f"Device {dev.device_id} scheduled outside allowed window at {active_steps}"
            )
        if active_steps and max(active_steps) >= dev.deadline_step:
            violations.append(
                f"Device {dev.device_id} runs at/after deadline_step={dev.deadline_step}"
            )
        if not dev.interruptible and not is_contiguous_active_run(sched):
            violations.append(f"Non-interruptible device {dev.device_id} is non-contiguous")

    _, _, recomputed_total = compute_device_profiles_and_totals(
        scenario.background_demand_kw, scenario.devices, schedules_by_id=schedules_by_id
    )
    for h in range(scenario.horizon_hours):
        if abs(recomputed_total[h] - solver_demand_kw[h]) > tolerance_kw:
            violations.append(
                f"Hour {h} demand reconciliation mismatch: recomputed={recomputed_total[h]:.4f} "
                f"vs solver={solver_demand_kw[h]:.4f}"
            )
        if hard_capacity_kw is not None and recomputed_total[h] > (hard_capacity_kw + tolerance_kw):
            violations.append(
                f"Hour {h} total demand {recomputed_total[h]:.4f} kW exceeds hard limit "
                f"{hard_capacity_kw:.4f} kW"
            )
    return violations


def _build_milp_problem(
    scenario: FlexibleLoadScenario,
    *,
    horizon_hours: int,
    beyond_horizon_policy: str,
    hard_capacity_kw: float | None,
) -> tuple[
    pulp.LpProblem,
    pulp.LpVariable,
    dict[int, pulp.LpVariable],
    dict[str, dict[int, pulp.LpVariable]],
    dict[str, dict[int, pulp.LpVariable]],
    bool,
]:
    prob = pulp.LpProblem(f"GridSmart_MILP_{scenario.scenario_level}", pulp.LpMinimize)
    p_max = pulp.LpVariable("Pmax", lowBound=0.0, cat="Continuous")
    d_vars = {
        t: pulp.LpVariable(f"D_{t}", lowBound=0.0, cat="Continuous") for t in range(horizon_hours)
    }

    x_vars: dict[str, dict[int, pulp.LpVariable]] = {}
    s_vars: dict[str, dict[int, pulp.LpVariable]] = {}
    structural_infeasible = False

    for dev in scenario.devices:
        allowed, valid_starts = _resolve_device_windows(
            dev, horizon_hours=horizon_hours, beyond_horizon_policy=beyond_horizon_policy
        )
        if not dev.enabled:
            x_vars[dev.device_id] = {}
            s_vars[dev.device_id] = {}
            continue

        if len(allowed) < dev.required_duration_hours or (
            not dev.interruptible and not valid_starts
        ):
            structural_infeasible = True

        x_i = {t: pulp.LpVariable(f"x_{dev.device_id}_{t}", cat="Binary") for t in allowed}
        x_vars[dev.device_id] = x_i

        if dev.interruptible:
            s_vars[dev.device_id] = {}
            prob += (
                pulp.lpSum(x_i.values()) == dev.required_duration_hours,
                f"energy_dur_{dev.device_id}",
            )
        else:
            s_i = {s: pulp.LpVariable(f"s_{dev.device_id}_{s}", cat="Binary") for s in valid_starts}
            s_vars[dev.device_id] = s_i
            prob += pulp.lpSum(s_i.values()) == 1, f"one_start_{dev.device_id}"
            dur = dev.required_duration_hours
            for t in allowed:
                covering_starts = [s_i[s] for s in valid_starts if s <= t < (s + dur)]
                prob += x_i[t] == pulp.lpSum(covering_starts), f"link_{dev.device_id}_{t}"

    for t in range(horizon_hours):
        bg_t = float(scenario.background_demand_kw[t])
        active_load_t = pulp.lpSum(
            dev.rated_power_kw * x_vars[dev.device_id][t]
            for dev in scenario.devices
            if dev.enabled and t in x_vars[dev.device_id]
        )
        prob += d_vars[t] == bg_t + active_load_t, f"total_demand_{t}"
        prob += d_vars[t] <= p_max, f"peak_cap_{t}"
        if hard_capacity_kw is not None:
            prob += d_vars[t] <= hard_capacity_kw, f"hard_grid_limit_{t}"

    prob += p_max, "Minimize_Peak_Demand"
    return prob, p_max, d_vars, x_vars, s_vars, structural_infeasible


def _extract_schedules(
    scenario: FlexibleLoadScenario,
    x_vars: dict[str, dict[int, pulp.LpVariable]],
    horizon_hours: int,
) -> dict[str, list[int]]:
    schedules: dict[str, list[int]] = {}
    for dev in scenario.devices:
        if not dev.enabled:
            schedules[dev.device_id] = [0] * horizon_hours
            continue
        x_i = x_vars[dev.device_id]
        schedules[dev.device_id] = [
            1 if (t in x_i and round(float(pulp.value(x_i[t]) or 0.0)) == 1) else 0
            for t in range(horizon_hours)
        ]
    return schedules


def _first_active_step(schedule: list[int]) -> int | None:
    ones = [idx for idx, v in enumerate(schedule) if v == 1]
    return ones[0] if ones else None


def optimize_peak_load(
    scenario: FlexibleLoadScenario,
    settings: OptimizationSettings | None = None,
    *,
    hard_capacity_override_kw: float | None = None,
) -> OptimizationResult:
    """Formulate, solve, and independently verify MILP peak-load minimization."""
    cfg = settings or load_optimization_settings()
    horizon = cfg.optimization.horizon_hours
    hard_cap = (
        hard_capacity_override_kw
        if hard_capacity_override_kw is not None
        else cfg.optimization.hard_capacity_kw
    )

    solver = verify_solver_available(cfg.solver)
    prob, p_max, d_vars, x_vars, s_vars, structural_infeasible = _build_milp_problem(
        scenario,
        horizon_hours=horizon,
        beyond_horizon_policy=cfg.optimization.beyond_horizon_policy,
        hard_capacity_kw=hard_cap,
    )

    binary_count = sum(
        1
        for v in prob.variables()
        if v.cat == pulp.LpInteger and v.lowBound == 0 and v.upBound == 1
    )
    constraint_count = len(prob.constraints)

    opt_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_DNS,
            f"{scenario.scenario_id}|{hard_cap}|{cfg.optimization.minimize_start_deviation}|"
            f"{cfg.solver.random_seed}",
        )
    )

    if structural_infeasible:
        diag = SolverDiagnostics(
            solver_name=cfg.solver.name,
            status="infeasible",
            raw_lp_status=pulp.LpStatusInfeasible,
            raw_lp_status_label=pulp.LpStatus[pulp.LpStatusInfeasible],
            raw_solution_status=pulp.LpSolutionInfeasible,
            raw_solution_status_label=pulp.LpSolution[pulp.LpSolutionInfeasible],
            solve_time_seconds=0.0,
            binary_variable_count=binary_count,
            constraint_count=constraint_count,
            time_limit_seconds=cfg.solver.time_limit_seconds,
            hard_capacity_kw=hard_cap,
            validation_passed=False,
            message="Scenario has structurally infeasible device duration vs allowed window.",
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
            formulation_assumptions=_FORMULATION_ASSUMPTIONS,
            background_demand_kw=scenario.background_demand_kw,
            original_flexible_kw=scenario.flexible_demand_kw,
            original_total_kw=scenario.original_total_demand_kw,
            original_peak_kw=scenario.original_peak_kw,
            background_total_kwh=scenario.background_total_kwh,
            original_total_kwh=scenario.original_total_kwh,
            flexible_energy_preserved=False,
        )

    t0 = time.perf_counter()
    lp_status = prob.solve(solver)
    solve_s = time.perf_counter() - t0
    sol_status = prob.sol_status
    status = _map_solver_status(lp_status, sol_status, solve_s, cfg.solver.time_limit_seconds)

    if status not in ("optimal", "feasible"):
        diag = SolverDiagnostics(
            solver_name=cfg.solver.name,
            status=status,
            raw_lp_status=int(lp_status),
            raw_lp_status_label=pulp.LpStatus.get(lp_status, "Unknown"),
            raw_solution_status=int(sol_status),
            raw_solution_status_label=pulp.LpSolution.get(sol_status, "Unknown"),
            solve_time_seconds=round(solve_s, 4),
            binary_variable_count=binary_count,
            constraint_count=constraint_count,
            time_limit_seconds=cfg.solver.time_limit_seconds,
            hard_capacity_kw=hard_cap,
            validation_passed=False,
            message=f"MILP solver terminated with non-solution status '{status}'.",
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
            status=status,
            is_valid_schedule=False,
            diagnostics=diag,
            formulation_assumptions=_FORMULATION_ASSUMPTIONS,
            background_demand_kw=scenario.background_demand_kw,
            original_flexible_kw=scenario.flexible_demand_kw,
            original_total_kw=scenario.original_total_demand_kw,
            original_peak_kw=scenario.original_peak_kw,
            background_total_kwh=scenario.background_total_kwh,
            original_total_kwh=scenario.original_total_kwh,
            flexible_energy_preserved=False,
        )

    pmax_star = float(pulp.value(p_max) or 0.0)
    primary_schedules = _extract_schedules(scenario, x_vars, horizon)
    primary_solver_d = [float(pulp.value(d_vars[t]) or 0.0) for t in range(horizon)]

    best_schedules = primary_schedules
    best_solver_d = primary_solver_d
    sec_time_s = 0.0
    secondary_applied = False

    # Lexicographic secondary pass: minimize start deviation at fixed optimal peak Pmax*
    if status == "optimal" and cfg.optimization.minimize_start_deviation:
        prob += (
            p_max <= pmax_star + cfg.optimization.secondary_peak_tolerance_kw,
            "fix_optimal_pmax",
        )
        deviation_terms: list[pulp.LpAffineExpression] = []
        for dev in scenario.devices:
            if not dev.enabled:
                continue
            orig_start = _first_active_step(dev.original_schedule) or dev.earliest_step
            if not dev.interruptible and s_vars[dev.device_id]:
                for s_val, s_var in s_vars[dev.device_id].items():
                    dist = abs(s_val - orig_start)
                    if dist > 0:
                        deviation_terms.append(dist * s_var)
            else:
                for t_val, x_var in x_vars[dev.device_id].items():
                    if dev.original_schedule[t_val] == 1:
                        deviation_terms.append(1.0 - x_var)
                    else:
                        deviation_terms.append(x_var)

        if deviation_terms:
            prob.setObjective(pulp.lpSum(deviation_terms))
            sec_solver = verify_solver_available(cfg.solver)
            t1 = time.perf_counter()
            sec_lp = prob.solve(sec_solver)
            sec_time_s = time.perf_counter() - t1
            sec_status = _map_solver_status(
                sec_lp, prob.sol_status, sec_time_s, cfg.solver.time_limit_seconds
            )
            if sec_status in ("optimal", "feasible"):
                cand_scheds = _extract_schedules(scenario, x_vars, horizon)
                cand_d = [float(pulp.value(d_vars[t]) or 0.0) for t in range(horizon)]
                cand_viol = validate_optimized_schedule(
                    scenario,
                    schedules_by_id=cand_scheds,
                    solver_demand_kw=cand_d,
                    hard_capacity_kw=hard_cap,
                    tolerance_kw=cfg.optimization.validation_tolerance_kw,
                )
                if not cand_viol and max(cand_d) <= (
                    pmax_star + cfg.optimization.secondary_peak_tolerance_kw
                ):
                    best_schedules = cand_scheds
                    best_solver_d = cand_d
                    secondary_applied = True

    violations = validate_optimized_schedule(
        scenario,
        schedules_by_id=best_schedules,
        solver_demand_kw=best_solver_d,
        hard_capacity_kw=hard_cap,
        tolerance_kw=cfg.optimization.validation_tolerance_kw,
    )
    if violations:
        raise ProcessingError(
            f"Independent schedule validator rejected MILP output: {'; '.join(violations)}"
        )

    opt_profiles, opt_flex_kw, opt_total_kw = compute_device_profiles_and_totals(
        scenario.background_demand_kw, scenario.devices, schedules_by_id=best_schedules
    )
    opt_peak_kw = float(max(opt_total_kw))
    opt_total_kwh = float(sum(opt_total_kw))
    opt_flex_kwh = float(sum(opt_flex_kw))
    energy_preserved = abs(opt_flex_kwh - scenario.flexible_total_kwh) <= 1e-4

    # Verify optimal peak does not exceed original peak when original meets hard cap
    orig_meets_hard_cap = (
        hard_cap is None
        or scenario.original_peak_kw <= hard_cap + cfg.optimization.validation_tolerance_kw
    )
    if (
        status == "optimal"
        and orig_meets_hard_cap
        and opt_peak_kw > scenario.original_peak_kw + cfg.optimization.peak_comparison_tolerance_kw
    ):
        raise ProcessingError(
            f"Optimal peak ({opt_peak_kw:.4f} kW) unexpectedly exceeded feasible original peak "
            f"({scenario.original_peak_kw:.4f} kW)"
        )

    peak_reduction_kw = float(scenario.original_peak_kw - opt_peak_kw)
    peak_reduction_pct = (
        float((peak_reduction_kw / scenario.original_peak_kw) * 100.0)
        if scenario.original_peak_kw > 0.0
        else 0.0
    )

    comparisons: list[DeviceScheduleComparison] = []
    for dev, prof in zip(scenario.devices, opt_profiles, strict=True):
        opt_sched = best_schedules[dev.device_id]
        orig_s = _first_active_step(dev.original_schedule)
        opt_s = _first_active_step(opt_sched)
        shift = (opt_s - orig_s) if (orig_s is not None and opt_s is not None) else 0
        comparisons.append(
            DeviceScheduleComparison(
                device_id=dev.device_id,
                device_type=dev.device_type,
                enabled=dev.enabled,
                interruptible=dev.interruptible,
                rated_power_kw=dev.rated_power_kw,
                required_energy_kwh=dev.required_energy_kwh,
                original_schedule=dev.original_schedule,
                optimized_schedule=opt_sched,
                original_start_step=orig_s,
                optimized_start_step=opt_s,
                start_shift_hours=shift,
                delivered_energy_kwh=prof.total_kwh,
            )
        )

    diag = SolverDiagnostics(
        solver_name=cfg.solver.name,
        status=status,
        raw_lp_status=int(lp_status),
        raw_lp_status_label=pulp.LpStatus.get(lp_status, "Unknown"),
        raw_solution_status=int(sol_status),
        raw_solution_status_label=pulp.LpSolution.get(sol_status, "Unknown"),
        solve_time_seconds=round(solve_s, 4),
        secondary_solve_time_seconds=round(sec_time_s, 4),
        secondary_applied=secondary_applied,
        binary_variable_count=binary_count,
        constraint_count=constraint_count,
        time_limit_seconds=cfg.solver.time_limit_seconds,
        hard_capacity_kw=hard_cap,
        validation_passed=True,
        message=(
            f"MILP solved with status='{status}', peak reduced from "
            f"{scenario.original_peak_kw:,.2f} kW to {opt_peak_kw:,.2f} kW "
            f"(-{peak_reduction_kw:,.2f} kW / {peak_reduction_pct:.3f}%)."
        ),
    )

    logger.info(
        "milp_optimization_completed",
        extra={
            "optimization_id": opt_id,
            "scenario_id": scenario.scenario_id,
            "status": status,
            "original_peak_kw": round(scenario.original_peak_kw, 3),
            "optimized_peak_kw": round(opt_peak_kw, 3),
            "peak_reduction_kw": round(peak_reduction_kw, 3),
            "solve_time_seconds": diag.solve_time_seconds,
            "secondary_applied": secondary_applied,
        },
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
        status=status,
        is_valid_schedule=True,
        diagnostics=diag,
        formulation_assumptions=_FORMULATION_ASSUMPTIONS,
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
