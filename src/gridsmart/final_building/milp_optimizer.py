"""Pure peak-demand minimization MILP engine (Minimize P_max) for 200 flats."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import pulp


@dataclass
class FinalOptimizationOutput:
    optimization_id: str
    forecast_date: str
    status: str
    solve_time_seconds: float
    is_valid: bool
    constraint_violations: list[str]
    original_peak_kw: float
    optimized_peak_kw: float
    peak_reduction_kw: float
    peak_reduction_pct: float
    total_energy_before_kwh: float
    total_energy_after_kwh: float
    energy_conserved: bool
    flexibility_level: str
    flexibility_share_pct: float
    selected_flexible_energy_kwh: float
    total_daily_energy_kwh: float
    flats_with_schedule_changes: int
    appliances_considered: int
    appliances_rescheduled: int
    appliances_unchanged: int
    hourly_timestamps: list[str]
    fixed_background_kw: list[float]
    original_flexible_kw: list[float]
    optimized_flexible_kw: list[float]
    original_total_kw: list[float]
    optimized_total_kw: list[float]
    device_recommendations: list[dict[str, Any]]


def _fmt_slots(slots: list[int], base_dt: pd.Timestamp) -> str:
    if not slots:
        return "None"
    slots = sorted(slots)
    ranges: list[tuple[int, int]] = []
    a = b = slots[0]
    for s in slots[1:]:
        if s == b + 1:
            b = s
        else:
            ranges.append((a, b + 1))
            a = b = s
    ranges.append((a, b + 1))
    out: list[str] = []
    for x, y in ranges:
        tx = (base_dt + pd.Timedelta(hours=x)).strftime("%H:%M")
        ty = "24:00" if y == 24 else (base_dt + pd.Timedelta(hours=y)).strftime("%H:%M")
        out.append(f"{tx}–{ty}")
    return ", ".join(out)


def run_final_building_milp(
    *,
    forecast_date: str,
    hourly_total_demand_kw: list[float],
    requests_df: pd.DataFrame,
    flats_df: pd.DataFrame,
    appliances_df: pd.DataFrame,
    allowed_floors: list[int] | None = None,
    allowed_categories: list[str] | None = None,
    flexibility_level: str = "default",
    custom_flexibility_pct: float | None = None,
    min_start_hour: int | None = None,
) -> FinalOptimizationOutput:
    """Jointly optimize eligible appliances across all 200 flats on the selected date only."""
    t0 = time.perf_counter()
    if len(hourly_total_demand_kw) != 24:
        raise ValueError("hourly_total_demand_kw must have 24 hourly values")

    base_dt = pd.Timestamp(f"{forecast_date} 00:00:00")
    horizon_24 = 24
    ext_total = list(hourly_total_demand_kw)

    flats_map = flats_df.set_index("Flat_ID").to_dict(orient="index")
    apps_map = appliances_df.set_index("Device_ID").to_dict(orient="index")

    day_reqs = requests_df[requests_df["Request_Date"].astype(str) == forecast_date].copy()
    if day_reqs.empty and not requests_df.empty:
        fb = str(requests_df["Request_Date"].iloc[0])
        day_reqs = requests_df[requests_df["Request_Date"].astype(str) == fb].copy()
        delta = base_dt - pd.Timestamp(f"{fb} 00:00:00")
        for col in (
            "Original_Start_Timestamp",
            "Original_End_Timestamp",
            "Earliest_Available_Timestamp",
            "Latest_Completion_Timestamp",
        ):
            day_reqs[col] = (pd.to_datetime(day_reqs[col]) + delta).dt.strftime("%Y-%m-%d %H:%M:%S")

    floor_set = set(allowed_floors) if allowed_floors else None
    cat_set = set(allowed_categories) if allowed_categories else None

    devices: list[dict[str, Any]] = []
    orig_flex = np.zeros(horizon_24, dtype=np.float64)

    for row in day_reqs.to_dict(orient="records"):
        fid = str(row["Flat_ID"])
        did = str(row["Device_ID"])
        f_info = flats_map.get(fid, {})
        a_info = apps_map.get(did, {})
        floor_num = int(f_info.get("Floor_Number", 1))
        cat = str(a_info.get("Appliance_Category", row["Appliance_Name"]))
        is_flex = bool(a_info.get("Is_Flexible", True))

        dur_h = max(1, min(horizon_24, int(round(float(row["Required_Operating_Duration_Hours"])))))
        power_kw = float(row["Required_Energy_kWh"]) / dur_h
        orig_s = int(
            round(
                (pd.Timestamp(row["Original_Start_Timestamp"]) - base_dt).total_seconds() / 3600.0
            )
        )
        orig_s = max(0, min(horizon_24 - dur_h, orig_s))
        orig_slots = list(range(orig_s, orig_s + dur_h))

        raw_early = int(
            round(
                (pd.Timestamp(row["Earliest_Available_Timestamp"]) - base_dt).total_seconds()
                / 3600.0
            )
        )
        raw_late = int(
            round(
                (pd.Timestamp(row["Latest_Completion_Timestamp"]) - base_dt).total_seconds()
                / 3600.0
            )
        )
        # Strictly clamp operating window to the selected date (00:00 to 24:00)
        early_s = max(0, min(orig_s, raw_early))
        late_e = min(horizon_24, max(orig_s + dur_h, raw_late))
        if min_start_hour is not None:
            # Protect appliances that already started/completed before min_start_hour
            if orig_s < min_start_hour:
                early_s = orig_s
                late_e = orig_s + dur_h
            else:
                early_s = max(early_s, min_start_hour)
        # Ensure flexible requests never exceed 70% of forecasted hourly demand at any slot
        exceeds_cap = any(
            orig_flex[s] + power_kw > ext_total[s] * 0.70 for s in orig_slots
        )
        if not exceeds_cap:
            for s in orig_slots:
                orig_flex[s] += power_kw
        else:
            continue

        fl_ok = floor_set is None or floor_num in floor_set
        ct_ok = (
            cat_set is None or cat in ct_ok_val(cat_set) or str(row["Appliance_Name"]) in cat_set
        )
        window_ok = (late_e - early_s) >= dur_h and (
            min_start_hour is None or orig_s >= min_start_hour
        )
        can_shift = is_flex and fl_ok and ct_ok and window_ok

        devices.append(
            {
                "request_id": str(row["Request_ID"]),
                "flat_id": fid,
                "flat_number": str(row["Flat_Number"]),
                "floor_number": floor_num,
                "resident_name": str(f_info.get("Resident_Name", "Resident")),
                "device_id": did,
                "appliance_name": str(row["Appliance_Name"]),
                "category": cat,
                "power_kw": power_kw,
                "dur_h": dur_h,
                "required_energy_kwh": float(row["Required_Energy_kWh"]),
                "is_interruptible": bool(row["Is_Interruptible"]),
                "can_shift": can_shift,
                "orig_slots": orig_slots,
                "early_s": early_s,
                "late_e": late_e,
                "flat_max_kw": float(f_info.get("Maximum_Allowed_Load_kW", 10.0)),
            }
        )

    # Apply flexibility level selection (energy share of daily demand, never altering power)
    norm_level = (flexibility_level or "default").strip().lower()
    preset_pct_map = {"low": 5.0, "medium": 10.0, "high": 18.0}
    target_pct: float | None = None
    if norm_level in preset_pct_map:
        target_pct = preset_pct_map[norm_level]
    elif norm_level == "custom":
        target_pct = max(1.0, min(100.0, float(custom_flexibility_pct or 10.0)))
    else:
        norm_level = "default"

    total_daily_energy_kwh = round(float(sum(hourly_total_demand_kw)), 2)
    eligible_indices = [i for i, d in enumerate(devices) if d["can_shift"]]
    if target_pct is not None and eligible_indices:
        target_kwh = total_daily_energy_kwh * (target_pct / 100.0)
        eligible_indices.sort(
            key=lambda i: (
                -max(
                    (hourly_total_demand_kw[s] for s in devices[i]["orig_slots"] if s < 24),
                    default=0.0,
                ),
                -devices[i]["required_energy_kwh"],
                devices[i]["request_id"],
            )
        )
        acc_kwh = 0.0
        selected_set: set[int] = set()
        for idx in eligible_indices:
            if acc_kwh >= target_kwh and selected_set:
                break
            selected_set.add(idx)
            acc_kwh += devices[idx]["required_energy_kwh"]
        for idx in eligible_indices:
            if idx not in selected_set:
                devices[idx]["can_shift"] = False

    selected_flexible_energy_kwh = round(
        sum(d["required_energy_kwh"] for d in devices if d["can_shift"]), 2
    )
    actual_flex_share_pct = round(
        (selected_flexible_energy_kwh / max(1e-6, total_daily_energy_kwh)) * 100.0, 2
    )

    # Zero flexible-load double counting: B[t] = Total[t] - OrigFlex[t], B[t] >= 0
    orig_tot_arr = np.array(ext_total, dtype=np.float64)
    fixed_bg = np.maximum(0.0, orig_tot_arr - orig_flex)
    reconciled_orig = fixed_bg + orig_flex

    prob = pulp.LpProblem("GridSmart_Peak_Minimization", pulp.LpMinimize)
    x_vars: dict[tuple[int, int], pulp.LpVariable] = {}
    start_vars: dict[tuple[int, int], pulp.LpVariable] = {}
    abs_dev: list[pulp.LpVariable] = []

    for idx, dev in enumerate(devices):
        if not dev["can_shift"]:
            continue
        allowed = list(range(dev["early_s"], dev["late_e"]))
        for t in allowed:
            x_vars[(idx, t)] = pulp.LpVariable(f"x_{idx}_{t}", cat="Binary")
        prob += pulp.lpSum(x_vars[(idx, t)] for t in allowed) == dev["dur_h"], f"dur_{idx}"

        if not dev["is_interruptible"]:
            starts = list(range(dev["early_s"], dev["late_e"] - dev["dur_h"] + 1))
            for s in starts:
                start_vars[(idx, s)] = pulp.LpVariable(f"s_{idx}_{s}", cat="Binary")
            prob += pulp.lpSum(start_vars[(idx, s)] for s in starts) == 1, f"one_{idx}"
            for t in allowed:
                cov = [s for s in starts if s <= t < s + dev["dur_h"]]
                prob += (
                    x_vars[(idx, t)] == pulp.lpSum(start_vars[(idx, s)] for s in cov),
                    f"cnt_{idx}_{t}",
                )
            exp_s = pulp.lpSum(s * start_vars[(idx, s)] for s in starts)
            dp = pulp.LpVariable(f"dp_{idx}", lowBound=0)
            dn = pulp.LpVariable(f"dn_{idx}", lowBound=0)
            prob += exp_s - dev["orig_slots"][0] == dp - dn
            abs_dev.append(dp + dn)
        else:
            # Prefer original slots for interruptible appliances unless shifting reduces P_max
            for t in dev["orig_slots"]:
                if (idx, t) in x_vars:
                    abs_dev.append(1.0 - x_vars[(idx, t)])

    fixed_opt_flex = np.zeros(horizon_24, dtype=np.float64)
    for dev in devices:
        if not dev["can_shift"]:
            for t in dev["orig_slots"]:
                fixed_opt_flex[t] += dev["power_kw"]

    p_max = pulp.LpVariable("P_max_kW", lowBound=0)
    for t in range(horizon_24):
        flex_t = pulp.lpSum(
            dev["power_kw"] * x_vars[(idx, t)]
            for idx, dev in enumerate(devices)
            if (idx, t) in x_vars
        )
        tot_t = float(fixed_bg[t] + fixed_opt_flex[t]) + flex_t
        if min_start_hour is None or t >= min_start_hour:
            prob += p_max >= tot_t, f"peak_{t}"

    # Per-flat capacity protection
    by_flat: dict[str, list[int]] = {}
    for idx, dev in enumerate(devices):
        by_flat.setdefault(dev["flat_id"], []).append(idx)
    for fid, idxs in by_flat.items():
        fmax = devices[idxs[0]]["flat_max_kw"]
        for t in range(horizon_24):
            fl_flex = pulp.lpSum(
                devices[i]["power_kw"] * x_vars[(i, t)] for i in idxs if (i, t) in x_vars
            ) + sum(
                devices[i]["power_kw"]
                for i in idxs
                if not devices[i]["can_shift"] and t in devices[i]["orig_slots"]
            )
            prob += fl_flex <= fmax, f"fcap_{fid}_{t}"

    # Pure peak minimization objective (tiny 1e-4 shift tie-breaker only, ZERO cost terms)
    prob += p_max + (1e-4 * pulp.lpSum(abs_dev) if abs_dev else 0.0)

    solver = pulp.HiGHS(mip=True, msg=False, gapRel=0.0005, timeLimit=15, threads=1)
    prob.solve(solver)
    elapsed = round(time.perf_counter() - t0, 4)

    lp_stat = pulp.LpStatus[prob.status].lower()
    status = (
        "optimal"
        if lp_stat == "optimal"
        else ("infeasible" if lp_stat == "infeasible" else lp_stat)
    )

    opt_flex = np.zeros(horizon_24, dtype=np.float64)
    violations: list[str] = []
    recs: list[dict[str, Any]] = []
    shifted_flats: set[str] = set()
    rescheduled = 0
    unchanged = 0

    for idx, dev in enumerate(devices):
        if dev["can_shift"] and status in ("optimal", "feasible"):
            opt_slots = [
                t
                for t in range(dev["early_s"], dev["late_e"])
                if (idx, t) in x_vars and (pulp.value(x_vars[(idx, t)]) or 0.0) > 0.5
            ]
            if len(opt_slots) != dev["dur_h"]:
                violations.append(
                    f"{dev['device_id']}: duration {len(opt_slots)} != {dev['dur_h']}"
                )
        else:
            opt_slots = list(dev["orig_slots"])

        for t in opt_slots:
            opt_flex[t] += dev["power_kw"]

        was_shifted = sorted(opt_slots) != sorted(dev["orig_slots"])
        if was_shifted:
            shifted_flats.add(dev["flat_id"])
            rescheduled += 1
        else:
            unchanged += 1

        deliv_kwh = round(dev["power_kw"] * len(opt_slots), 3)
        recs.append(
            {
                "request_id": dev["request_id"],
                "flat_id": dev["flat_id"],
                "flat_number": dev["flat_number"],
                "floor_number": dev["floor_number"],
                "resident_name": dev["resident_name"],
                "device_id": dev["device_id"],
                "appliance_name": dev["appliance_name"],
                "category": dev["category"],
                "power_kw": round(dev["power_kw"], 3),
                "is_interruptible": dev["is_interruptible"],
                "was_shifted": was_shifted,
                "original_slots": dev["orig_slots"],
                "recommended_slots": opt_slots,
                "original_time": _fmt_slots(dev["orig_slots"], base_dt),
                "recommended_time": _fmt_slots(opt_slots, base_dt),
                "required_duration_hours": dev["dur_h"],
                "required_energy_kwh": dev["required_energy_kwh"],
                "delivered_energy_kwh": deliv_kwh,
                "shifted_energy_kwh": deliv_kwh if was_shifted else 0.0,
                "constraint_status": (
                    "All constraints satisfied"
                    if len(opt_slots) == dev["dur_h"]
                    else "Constraint violation"
                ),
            }
        )

    opt_tot_arr = fixed_bg + opt_flex
    orig_24 = reconciled_orig[:horizon_24]
    opt_24 = opt_tot_arr[:horizon_24]
    orig_pk = float(np.max(orig_24))
    opt_pk = float(np.max(opt_24))
    cmp_orig_pk = (
        float(np.max(orig_24[min_start_hour:]))
        if min_start_hour is not None and min_start_hour < horizon_24
        else orig_pk
    )
    cmp_opt_pk = (
        float(np.max(opt_24[min_start_hour:]))
        if min_start_hour is not None and min_start_hour < horizon_24
        else opt_pk
    )

    # Preserve original schedules if no peak reduction was achieved
    if cmp_opt_pk >= cmp_orig_pk - 1e-3 and rescheduled > 0:
        opt_flex = np.array(orig_flex, dtype=np.float64)
        opt_tot_arr = fixed_bg + opt_flex
        opt_24 = opt_tot_arr[:horizon_24]
        opt_pk = float(np.max(opt_24))
        shifted_flats.clear()
        rescheduled = 0
        unchanged = len(devices)
        for idx, rec in enumerate(recs):
            orig_slots = devices[idx]["orig_slots"]
            rec["was_shifted"] = False
            rec["recommended_slots"] = list(orig_slots)
            rec["recommended_time"] = rec["original_time"]
            rec["shifted_energy_kwh"] = 0.0
            rec["delivered_energy_kwh"] = round(devices[idx]["power_kw"] * len(orig_slots), 3)
    pk_red = max(0.0, orig_pk - opt_pk)
    pk_pct = (pk_red / orig_pk * 100.0) if orig_pk > 0.0 else 0.0
    e_before = round(float(np.sum(reconciled_orig)), 2)
    e_after = round(float(np.sum(opt_tot_arr)), 2)
    is_valid = status in ("optimal", "feasible") and len(violations) == 0

    return FinalOptimizationOutput(
        optimization_id=str(uuid.uuid4()),
        forecast_date=forecast_date,
        status=status if is_valid else "infeasible",
        solve_time_seconds=elapsed,
        is_valid=is_valid,
        constraint_violations=violations,
        original_peak_kw=round(orig_pk, 2),
        optimized_peak_kw=round(opt_pk, 2),
        peak_reduction_kw=round(pk_red, 2),
        peak_reduction_pct=round(pk_pct, 2),
        total_energy_before_kwh=e_before,
        total_energy_after_kwh=e_after,
        energy_conserved=abs(e_before - e_after) < 1e-1,
        flexibility_level=norm_level,
        flexibility_share_pct=actual_flex_share_pct,
        selected_flexible_energy_kwh=selected_flexible_energy_kwh,
        total_daily_energy_kwh=total_daily_energy_kwh,
        flats_with_schedule_changes=len(shifted_flats),
        appliances_considered=len(devices),
        appliances_rescheduled=rescheduled,
        appliances_unchanged=unchanged,
        hourly_timestamps=[
            (base_dt + pd.Timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S")
            for h in range(horizon_24)
        ],
        fixed_background_kw=[round(float(fixed_bg[h]), 2) for h in range(horizon_24)],
        original_flexible_kw=[round(float(orig_flex[h]), 2) for h in range(horizon_24)],
        optimized_flexible_kw=[round(float(opt_flex[h]), 2) for h in range(horizon_24)],
        original_total_kw=[round(float(orig_24[h]), 2) for h in range(horizon_24)],
        optimized_total_kw=[round(float(opt_24[h]), 2) for h in range(horizon_24)],
        device_recommendations=recs,
    )


def ct_ok_val(s: set[str]) -> set[str]:
    return s
