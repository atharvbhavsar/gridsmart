"""Flat-level coordinated MILP peak, cost, and balanced optimizer for GreenView Residency."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd
import pulp

OptimizationMode = Literal["peak", "cost", "balanced"]


@dataclass
class SocietyOptimizationOutput:
    optimization_id: str
    forecast_date: str
    mode: OptimizationMode
    status: str
    solve_time_seconds: float
    is_valid: bool
    constraint_violations: list[str]
    horizon_hours: int
    original_peak_kw: float
    optimized_peak_kw: float
    peak_reduction_kw: float
    peak_reduction_pct: float
    original_cost_inr: float
    optimized_cost_inr: float
    cost_savings_inr: float
    cost_savings_pct: float
    total_energy_before_kwh: float
    total_energy_after_kwh: float
    participating_flats: int
    total_eligible_devices: int
    rescheduled_devices: int
    hourly_timestamps: list[str]
    tariff_rates_inr: list[float]
    fixed_background_kw: list[float]
    original_flexible_kw: list[float]
    optimized_flexible_kw: list[float]
    original_total_kw: list[float]
    optimized_total_kw: list[float]
    building_summaries: list[dict[str, Any]]
    device_recommendations: list[dict[str, Any]]
    notifications: list[dict[str, Any]]


def _hour_tariff_rate(hour_of_day: int, tariff_map: dict[int, float]) -> float:
    return float(tariff_map.get(hour_of_day % 24, 7.20))


def _format_intervals(slots: list[int], base_dt: pd.Timestamp) -> str:
    if not slots:
        return "None"
    slots = sorted(slots)
    ranges: list[tuple[int, int]] = []
    start = prev = slots[0]
    for s in slots[1:]:
        if s == prev + 1:
            prev = s
        else:
            ranges.append((start, prev + 1))
            start = prev = s
    ranges.append((start, prev + 1))
    parts: list[str] = []
    for a, b in ranges:
        ta = (base_dt + pd.Timedelta(hours=a)).strftime("%H:%M")
        tb = (base_dt + pd.Timedelta(hours=b)).strftime("%H:%M")
        if b >= 24:
            parts.append(f"{ta}–{tb} (+1d)")
        else:
            parts.append(f"{ta}–{tb}")
    return ", ".join(parts)


def run_society_milp_optimization(
    *,
    forecast_date: str,
    hourly_total_demand_kw: list[float],
    requests_df: pd.DataFrame,
    flats_df: pd.DataFrame,
    residents_df: pd.DataFrame,
    appliances_df: pd.DataFrame,
    tariff_map: dict[int, float],
    mode: OptimizationMode = "balanced",
    allowed_buildings: list[str] | None = None,
    allowed_categories: list[str] | None = None,
    grid_capacity_kw: float | None = None,
    building_capacity_kw: float | None = None,
) -> SocietyOptimizationOutput:
    """Coordinate all eligible flat-level flexible devices in a single society-wide MILP."""
    t0 = time.perf_counter()
    base_dt = pd.Timestamp(f"{forecast_date} 00:00:00")
    horizon_24 = 24
    if len(hourly_total_demand_kw) != horizon_24:
        raise ValueError("hourly_total_demand_kw must have length 24")

    # Extended 36h grid supports overnight EV charging (e.g., 18:00 -> 07:00 next day)
    horizon_ext = 36
    # Repeat first 12h of forecast as next-morning background proxy for overnight horizon [24..35]
    ext_total = list(hourly_total_demand_kw) + list(hourly_total_demand_kw[:12])
    rates = [_hour_tariff_rate(h, tariff_map) for h in range(horizon_ext)]

    flats_idx = flats_df.set_index("Flat_ID").to_dict(orient="index")
    res_idx = residents_df.set_index("Flat_ID").to_dict(orient="index")
    app_idx = appliances_df.set_index("Device_ID").to_dict(orient="index")

    # Filter requests for this date (or fallback to first available date in requests_df)
    day_reqs = requests_df[requests_df["Request_Date"].astype(str) == forecast_date].copy()
    if day_reqs.empty and not requests_df.empty:
        fallback_date = str(requests_df["Request_Date"].iloc[0])
        day_reqs = requests_df[requests_df["Request_Date"].astype(str) == fallback_date].copy()
        shift_delta = base_dt - pd.Timestamp(f"{fallback_date} 00:00:00")
        for col in (
            "Original_Start_Timestamp",
            "Earliest_Available_Timestamp",
            "Latest_Completion_Timestamp",
        ):
            day_reqs[col] = (pd.to_datetime(day_reqs[col]) + shift_delta).dt.strftime(
                "%Y-%m-%d %H:%M:%S"
            )

    allowed_bld_set = set(allowed_buildings) if allowed_buildings else None
    allowed_cat_set = set(allowed_categories) if allowed_categories else None

    # Build device descriptors with exact original slots and allowed windows
    devices: list[dict[str, Any]] = []
    orig_flex_profile = np.zeros(horizon_ext, dtype=np.float64)

    for row in day_reqs.to_dict(orient="records"):
        fid = str(row["Flat_ID"])
        did = str(row["Device_ID"])
        f_info = flats_idx.get(fid, {})
        r_info = res_idx.get(fid, {})
        a_info = app_idx.get(did, {})
        bld_id = str(f_info.get("Building_ID", ""))
        bld_name = str(f_info.get("Building_Name", bld_id))
        cat = str(a_info.get("Device_Category", row["Device_Name"]))

        dur_h = max(1, int(round(float(row["Required_Operating_Duration_Hours"]))))
        power_kw = float(row["Required_Energy_kWh"]) / dur_h
        orig_s = int(
            round(
                (pd.Timestamp(row["Original_Start_Timestamp"]) - base_dt).total_seconds() / 3600.0
            )
        )
        orig_s = max(0, min(horizon_ext - dur_h, orig_s))
        orig_slots = list(range(orig_s, orig_s + dur_h))

        early_s = int(
            round(
                (pd.Timestamp(row["Earliest_Available_Timestamp"]) - base_dt).total_seconds()
                / 3600.0
            )
        )
        late_e = int(
            round(
                (pd.Timestamp(row["Latest_Completion_Timestamp"]) - base_dt).total_seconds()
                / 3600.0
            )
        )
        early_s = max(0, early_s)
        late_e = min(horizon_ext, max(early_s + dur_h, late_e))

        for s in orig_slots:
            orig_flex_profile[s] += power_kw

        consent = bool(row["Resident_Consent"]) and bool(
            f_info.get("Flexible_Load_Participation", True)
        )
        bld_ok = allowed_bld_set is None or bld_id in allowed_bld_set or bld_name in allowed_bld_set
        cat_ok = (
            allowed_cat_set is None
            or cat in allowed_cat_set
            or row["Device_Name"] in allowed_cat_set
        )
        can_shift = consent and bld_ok and cat_ok

        devices.append(
            {
                "request_id": str(row["Request_ID"]),
                "flat_id": fid,
                "flat_number": str(row["Flat_Number"]),
                "building_id": bld_id,
                "building_name": bld_name,
                "resident_name": str(r_info.get("Resident_Name", "Simulated Resident")),
                "device_id": did,
                "device_name": str(row["Device_Name"]),
                "device_category": cat,
                "power_kw": power_kw,
                "dur_h": dur_h,
                "required_energy_kwh": float(row["Required_Energy_kWh"]),
                "is_interruptible": bool(row["Is_Interruptible"]),
                "consent": consent,
                "can_shift": can_shift,
                "orig_slots": orig_slots,
                "early_s": early_s,
                "late_e": late_e,
                "flat_max_kw": float(f_info.get("Maximum_Allowed_Load_kW", 10.0)),
            }
        )

    # Zero double-counting decomposition: B[t] = Total[t] - OrigFlex[t]
    orig_total_arr = np.array(ext_total, dtype=np.float64)
    # If simulated request aggregate exceeds forecast in any slot, clamp >= 0
    fixed_bg_arr = np.maximum(0.0, orig_total_arr - orig_flex_profile)
    # Re-anchor original total so Original_Total = Fixed_Bg + Original_Flex identically
    reconciled_orig_total = fixed_bg_arr + orig_flex_profile

    # Build PuLP MILP
    prob = pulp.LpProblem("GridSmart_Society_MILP", pulp.LpMinimize)
    x_vars: dict[tuple[int, int], pulp.LpVariable] = {}
    start_vars: dict[tuple[int, int], pulp.LpVariable] = {}
    abs_shift_vars: list[pulp.LpVariable] = []

    for idx, dev in enumerate(devices):
        if not dev["can_shift"]:
            continue
        allowed_slots = list(range(dev["early_s"], dev["late_e"]))
        for t in allowed_slots:
            x_vars[(idx, t)] = pulp.LpVariable(f"x_{idx}_{t}", cat="Binary")

        # Energy / duration constraint
        prob += (
            pulp.lpSum(x_vars[(idx, t)] for t in allowed_slots) == dev["dur_h"],
            f"dur_{idx}",
        )

        # Non-interruptible continuity via binary start variables
        if not dev["is_interruptible"]:
            possible_starts = list(range(dev["early_s"], dev["late_e"] - dev["dur_h"] + 1))
            for s in possible_starts:
                start_vars[(idx, s)] = pulp.LpVariable(f"st_{idx}_{s}", cat="Binary")
            prob += (
                pulp.lpSum(start_vars[(idx, s)] for s in possible_starts) == 1,
                f"one_start_{idx}",
            )
            for t in allowed_slots:
                covering_starts = [s for s in possible_starts if s <= t < s + dev["dur_h"]]
                prob += (
                    x_vars[(idx, t)] == pulp.lpSum(start_vars[(idx, s)] for s in covering_starts),
                    f"cont_{idx}_{t}",
                )
            exp_start = pulp.lpSum(s * start_vars[(idx, s)] for s in possible_starts)
            dev_pos = pulp.LpVariable(f"dp_{idx}", lowBound=0)
            dev_neg = pulp.LpVariable(f"dn_{idx}", lowBound=0)
            prob += exp_start - dev["orig_slots"][0] == dev_pos - dev_neg
            abs_shift_vars.append(dev_pos + dev_neg)

    # Fixed load contribution from non-shifting devices
    fixed_opt_flex = np.zeros(horizon_ext, dtype=np.float64)
    for dev in devices:
        if not dev["can_shift"]:
            for t in dev["orig_slots"]:
                fixed_opt_flex[t] += dev["power_kw"]

    # Hourly society load expression & peak epigraph variable
    p_peak = pulp.LpVariable("society_peak_kw", lowBound=0)
    soc_load_exprs: list[pulp.LpAffineExpression] = []
    for t in range(horizon_ext):
        flex_t = pulp.lpSum(
            dev["power_kw"] * x_vars[(idx, t)]
            for idx, dev in enumerate(devices)
            if (idx, t) in x_vars
        )
        total_t = float(fixed_bg_arr[t] + fixed_opt_flex[t]) + flex_t
        soc_load_exprs.append(total_t)
        if t < horizon_24:
            prob += p_peak >= total_t, f"peak_cap_{t}"
        if grid_capacity_kw is not None:
            prob += total_t <= float(grid_capacity_kw), f"grid_limit_{t}"

    # Flat-level maximum demand constraints (each flat's flexible load <= flat_max_kw)
    devs_by_flat: dict[str, list[int]] = {}
    devs_by_bld: dict[str, list[int]] = {}
    for idx, dev in enumerate(devices):
        devs_by_flat.setdefault(dev["flat_id"], []).append(idx)
        devs_by_bld.setdefault(dev["building_id"], []).append(idx)

    for fid, d_indices in devs_by_flat.items():
        f_max = devices[d_indices[0]]["flat_max_kw"]
        for t in range(horizon_ext):
            flat_flex_t = pulp.lpSum(
                devices[idx]["power_kw"] * x_vars[(idx, t)]
                for idx in d_indices
                if (idx, t) in x_vars
            ) + sum(
                devices[idx]["power_kw"]
                for idx in d_indices
                if not devices[idx]["can_shift"] and t in devices[idx]["orig_slots"]
            )
            prob += flat_flex_t <= f_max, f"flat_max_{fid}_{t}"

    if building_capacity_kw is not None:
        for b_id, d_indices in devs_by_bld.items():
            for t in range(horizon_24):
                bld_bg = float(fixed_bg_arr[t]) * 0.25
                bld_flex = pulp.lpSum(
                    devices[idx]["power_kw"] * x_vars[(idx, t)]
                    for idx in d_indices
                    if (idx, t) in x_vars
                ) + sum(
                    devices[idx]["power_kw"]
                    for idx in d_indices
                    if not devices[idx]["can_shift"] and t in devices[idx]["orig_slots"]
                )
                prob += bld_bg + bld_flex <= float(building_capacity_kw), f"bld_cap_{b_id}_{t}"

    total_cost_expr = pulp.lpSum(rates[t] * soc_load_exprs[t] for t in range(horizon_24))
    shift_tie = 1e-4 * pulp.lpSum(abs_shift_vars) if abs_shift_vars else 0.0

    if mode == "peak":
        prob += p_peak + 1e-4 * total_cost_expr + shift_tie
    elif mode == "cost":
        prob += total_cost_expr + 0.05 * p_peak + shift_tie
    else:  # balanced
        prob += 10.0 * p_peak + total_cost_expr + shift_tie

    solver = pulp.HiGHS(mip=True, msg=False, gapRel=0.005, timeLimit=15, threads=1)
    prob.solve(solver)
    elapsed_s = round(time.perf_counter() - t0, 4)

    lp_status = pulp.LpStatus[prob.status].lower()
    if lp_status == "optimal":
        status = "optimal"
    elif lp_status == "infeasible":
        status = "infeasible"
    else:
        status = lp_status

    # Extract schedules & validate
    opt_flex_profile = np.zeros(horizon_ext, dtype=np.float64)
    violations: list[str] = []
    recs: list[dict[str, Any]] = []
    notifications: list[dict[str, Any]] = []
    rescheduled_count = 0
    participating_flats: set[str] = set()
    bld_stats: dict[str, dict[str, float]] = {}

    for idx, dev in enumerate(devices):
        if dev["can_shift"] and status in ("optimal", "feasible"):
            opt_slots = [
                t
                for t in range(dev["early_s"], dev["late_e"])
                if (idx, t) in x_vars and (pulp.value(x_vars[(idx, t)]) or 0.0) > 0.5
            ]
            if len(opt_slots) != dev["dur_h"]:
                violations.append(
                    f"{dev['device_id']}: duration mismatch {len(opt_slots)} != {dev['dur_h']}"
                )
        else:
            opt_slots = list(dev["orig_slots"])

        for t in opt_slots:
            opt_flex_profile[t] += dev["power_kw"]

        orig_cost = sum(dev["power_kw"] * rates[t] for t in dev["orig_slots"])
        opt_cost = sum(dev["power_kw"] * rates[t] for t in opt_slots)
        savings = round(orig_cost - opt_cost, 2)
        was_shifted = sorted(opt_slots) != sorted(dev["orig_slots"])
        if dev["can_shift"]:
            participating_flats.add(dev["flat_id"])
        if was_shifted:
            rescheduled_count += 1

        orig_lbl = _format_intervals(dev["orig_slots"], base_dt)
        rec_lbl = _format_intervals(opt_slots, base_dt)
        delivered_kwh = round(dev["power_kw"] * len(opt_slots), 3)
        shifted_kwh = delivered_kwh if was_shifted else 0.0

        b_entry = bld_stats.setdefault(
            dev["building_id"],
            {
                "building_id": dev["building_id"],
                "building_name": dev["building_name"],
                "devices_count": 0,
                "rescheduled_count": 0,
                "original_cost_inr": 0.0,
                "optimized_cost_inr": 0.0,
                "cost_savings_inr": 0.0,
            },
        )
        b_entry["devices_count"] += 1
        if was_shifted:
            b_entry["rescheduled_count"] += 1
        b_entry["original_cost_inr"] = round(b_entry["original_cost_inr"] + orig_cost, 2)
        b_entry["optimized_cost_inr"] = round(b_entry["optimized_cost_inr"] + opt_cost, 2)
        b_entry["cost_savings_inr"] = round(b_entry["cost_savings_inr"] + savings, 2)

        recs.append(
            {
                "request_id": dev["request_id"],
                "building_id": dev["building_id"],
                "building_name": dev["building_name"],
                "flat_id": dev["flat_id"],
                "flat_number": dev["flat_number"],
                "resident_name": dev["resident_name"],
                "device_id": dev["device_id"],
                "device_name": dev["device_name"],
                "device_category": dev["device_category"],
                "power_kw": round(dev["power_kw"], 3),
                "is_interruptible": dev["is_interruptible"],
                "optimization_consent": dev["consent"],
                "was_shifted": was_shifted,
                "original_slots": dev["orig_slots"],
                "recommended_slots": opt_slots,
                "original_intervals": orig_lbl,
                "recommended_intervals": rec_lbl,
                "original_energy_kwh": dev["required_energy_kwh"],
                "delivered_energy_kwh": delivered_kwh,
                "shifted_energy_kwh": shifted_kwh,
                "original_cost_inr": round(orig_cost, 2),
                "optimized_cost_inr": round(opt_cost, 2),
                "estimated_cost_savings_inr": savings,
                "constraint_satisfied": len(opt_slots) == dev["dur_h"],
            }
        )

        if was_shifted:
            notifications.append(
                {
                    "notification_id": f"NOTIF_{dev['request_id']}",
                    "flat_number": dev["flat_number"],
                    "resident_name": dev["resident_name"],
                    "device_name": dev["device_name"],
                    "recommended_time": rec_lbl,
                    "estimated_savings_inr": savings,
                    "delivery_mode": "simulated_demo_only",
                    "actually_sent": False,
                    "status": "Simulated Preview Only (External Messaging Disabled)",
                    "message": (
                        f"Dear resident of Flat {dev['flat_number']}, GridSmart recommends "
                        f"operating your {dev['device_name']} between {rec_lbl} instead of "
                        f"{orig_lbl} to help reduce GreenView Residency's peak demand. "
                        f"Your required operating duration and energy ({delivered_kwh:.2f} kWh) "
                        f"remain unchanged. Estimated energy-charge savings: INR {savings:.2f}."
                    ),
                }
            )

    opt_total_arr = fixed_bg_arr + opt_flex_profile
    orig_24 = reconciled_orig_total[:horizon_24]
    opt_24 = opt_total_arr[:horizon_24]

    orig_peak = float(np.max(orig_24))
    opt_peak = float(np.max(opt_24))
    peak_red_kw = max(0.0, orig_peak - opt_peak)
    peak_red_pct = (peak_red_kw / orig_peak * 100.0) if orig_peak > 0 else 0.0

    orig_cost_total = float(sum(orig_24[t] * rates[t] for t in range(horizon_24)))
    opt_cost_total = float(sum(opt_24[t] * rates[t] for t in range(horizon_24)))
    cost_save_inr = orig_cost_total - opt_cost_total
    cost_save_pct = (cost_save_inr / orig_cost_total * 100.0) if orig_cost_total > 0 else 0.0

    ts_list = [
        (base_dt + pd.Timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S") for h in range(horizon_24)
    ]
    is_valid = status in ("optimal", "feasible") and len(violations) == 0

    return SocietyOptimizationOutput(
        optimization_id=str(uuid.uuid4()),
        forecast_date=forecast_date,
        mode=mode,
        status=status if is_valid else "infeasible",
        solve_time_seconds=elapsed_s,
        is_valid=is_valid,
        constraint_violations=violations,
        horizon_hours=horizon_24,
        original_peak_kw=round(orig_peak, 2),
        optimized_peak_kw=round(opt_peak, 2),
        peak_reduction_kw=round(peak_red_kw, 2),
        peak_reduction_pct=round(peak_red_pct, 2),
        original_cost_inr=round(orig_cost_total, 2),
        optimized_cost_inr=round(opt_cost_total, 2),
        cost_savings_inr=round(cost_save_inr, 2),
        cost_savings_pct=round(cost_save_pct, 2),
        total_energy_before_kwh=round(float(np.sum(orig_total_arr)), 2),
        total_energy_after_kwh=round(float(np.sum(opt_total_arr)), 2),
        participating_flats=len(participating_flats),
        total_eligible_devices=len(devices),
        rescheduled_devices=rescheduled_count,
        hourly_timestamps=ts_list,
        tariff_rates_inr=[round(rates[t], 2) for t in range(horizon_24)],
        fixed_background_kw=[round(float(fixed_bg_arr[t]), 2) for t in range(horizon_24)],
        original_flexible_kw=[round(float(orig_flex_profile[t]), 2) for t in range(horizon_24)],
        optimized_flexible_kw=[round(float(opt_flex_profile[t]), 2) for t in range(horizon_24)],
        original_total_kw=[round(float(orig_24[t]), 2) for t in range(horizon_24)],
        optimized_total_kw=[round(float(opt_24[t]), 2) for t in range(horizon_24)],
        building_summaries=sorted(bld_stats.values(), key=lambda x: x["building_id"]),
        device_recommendations=recs,
        notifications=notifications,
    )
