"""Deterministic flexible electricity device simulator and profile aggregator."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Literal

import numpy as np

from gridsmart.exceptions import ConfigurationError, DataValidationError
from gridsmart.forecasting.schemas import ForecastResponse
from gridsmart.optimization.device_config import (
    DeviceSettings,
    DeviceTemplateConfig,
    load_device_settings,
)
from gridsmart.optimization.device_schemas import (
    DeviceDemandProfile,
    DeviceType,
    FlexibleDevice,
    FlexibleLoadScenario,
    ScenarioLevel,
)

_OVERNIGHT_CLOCK_HOURS = {21, 22, 23, 0, 1, 2, 3, 4, 5, 6}
_DEVICE_ORDER: tuple[DeviceType, ...] = (
    "ev_charger",
    "washing_machine",
    "water_heater",
    "water_pump",
)


def _longest_contiguous_slice(indices: list[int]) -> list[int]:
    if not indices:
        return []
    runs: list[list[int]] = [[indices[0]]]
    for idx in indices[1:]:
        if idx == runs[-1][-1] + 1:
            runs[-1].append(idx)
        else:
            runs.append([idx])
    return max(runs, key=len)


def _select_original_schedule(
    *,
    allowed_steps: list[int],
    duration: int,
    interruptible: bool,
    enabled: bool,
    background_kw: list[float],
    rng: np.random.Generator,
) -> list[int]:
    sched = [0] * 24
    if not enabled:
        return sched

    if not interruptible:
        # Collect all contiguous runs inside allowed_steps long enough to host `duration`
        candidates: list[list[int]] = []
        allowed_set = set(allowed_steps)
        for start in allowed_steps:
            block = list(range(start, start + duration))
            if all(step in allowed_set for step in block):
                candidates.append(block)
        if not candidates:
            raise DataValidationError(
                f"No contiguous window of length {duration} inside {allowed_steps}"
            )
        # Unoptimized baseline tends to pick higher-load daytime/evening slots within allowed steps
        scores = np.array([sum(background_kw[s] for s in blk) for blk in candidates], dtype=float)
        best_idx = (
            int(np.argmax(scores)) if rng.random() < 0.7 else int(rng.integers(len(candidates)))
        )
        for s in candidates[best_idx]:
            sched[s] = 1
        return sched

    # Interruptible baseline still biases toward convenience/higher-demand arrival slots
    ranked = sorted(allowed_steps, key=lambda h: background_kw[h], reverse=True)
    if rng.random() < 0.75:
        chosen = ranked[:duration]
    else:
        chosen = list(rng.choice(allowed_steps, size=duration, replace=False))
    for s in chosen:
        sched[int(s)] = 1
    return sched


def compute_device_profiles_and_totals(
    background_kw: list[float],
    devices: list[FlexibleDevice],
    *,
    schedules_by_id: dict[str, list[int]] | None = None,
) -> tuple[list[DeviceDemandProfile], list[float], list[float]]:
    """Compute per-device profiles, flexible totals, and combined totals without double counting."""
    if len(background_kw) != 24:
        raise DataValidationError(f"Expected 24 background hours, got {len(background_kw)}")

    flex_totals = [0.0] * 24
    profiles: list[DeviceDemandProfile] = []

    for dev in devices:
        sched = (
            schedules_by_id[dev.device_id]
            if (schedules_by_id is not None and dev.device_id in schedules_by_id)
            else dev.original_schedule
        )
        if len(sched) != 24:
            raise DataValidationError(f"Device {dev.device_id} schedule length must be 24")

        hourly_kw = [
            float(dev.rated_power_kw) if (dev.enabled and int(sched[h]) == 1) else 0.0
            for h in range(24)
        ]
        for h in range(24):
            flex_totals[h] += hourly_kw[h]

        profiles.append(
            DeviceDemandProfile(
                device_id=dev.device_id,
                device_type=dev.device_type,
                enabled=dev.enabled,
                hourly_kw=hourly_kw,
                total_kwh=float(sum(hourly_kw)),
            )
        )

    combined_totals = [float(background_kw[h] + flex_totals[h]) for h in range(24)]
    return profiles, flex_totals, combined_totals


_DEFAULT_FLEET_SHARE_PCT: dict[str, float] = {
    "low": 5.0,
    "medium": 10.0,
    "high": 18.0,
}

_REALISTIC_UNIT_KW: dict[DeviceType, float] = {
    "ev_charger": 7.4,
    "washing_machine": 2.2,
    "water_heater": 4.5,
    "water_pump": 15.0,
}


def generate_simulated_devices(
    forecast: ForecastResponse,
    settings: DeviceSettings | None = None,
    *,
    scenario_level: ScenarioLevel = "medium",
    seed_override: int | None = None,
    fleet_mode: Literal["reference", "community_fleets"] = "reference",
    target_flex_share_pct: float | None = None,
) -> FlexibleLoadScenario:
    """Generate a reproducible simulated flexible-load scenario stacked onto background forecast."""
    cfg = settings or load_device_settings()
    if scenario_level not in cfg.scenarios:
        raise ConfigurationError(f"Unknown scenario level: {scenario_level}")
    if len(forecast.predictions) != 24:
        raise DataValidationError("ForecastResponse must contain exactly 24 hourly points")

    ordered_pts = sorted(forecast.predictions, key=lambda p: p.timestamp_start)
    timestamps = [pt.timestamp_start for pt in ordered_pts]
    background_kw = [float(pt.predicted_kw) for pt in ordered_pts]

    seed = int(seed_override if seed_override is not None else cfg.simulation.random_seed)
    rng = np.random.default_rng(seed)
    counts_cfg = cfg.scenarios[scenario_level]
    use_fleets = fleet_mode == "community_fleets" or target_flex_share_pct is not None
    share_pct = (
        float(target_flex_share_pct)
        if target_flex_share_pct is not None
        else _DEFAULT_FLEET_SHARE_PCT.get(scenario_level, 10.0)
    )
    bg_peak_kw = max(background_kw) if background_kw else 1.0
    target_total_flex_kw = bg_peak_kw * (share_pct / 100.0)
    per_fleet_block_kw = target_total_flex_kw / 24.0  # 6 aggregated blocks x 4 device types

    devices: list[FlexibleDevice] = []
    for dev_type in _DEVICE_ORDER:
        if dev_type not in cfg.device_templates:
            raise ConfigurationError(f"Missing device template for {dev_type!r}")
        tmpl: DeviceTemplateConfig = cfg.device_templates[dev_type]
        n_units = 6 if use_fleets else int(getattr(counts_cfg, dev_type))

        for idx in range(1, n_units + 1):
            if use_fleets:
                unit_kw = _REALISTIC_UNIT_KW[dev_type]
                fleet_size = max(
                    1, int(round((per_fleet_block_kw * rng.uniform(0.85, 1.15)) / unit_kw))
                )
                rated_kw = float(round(fleet_size * unit_kw, 2))
                dev_id = f"fleet_{scenario_level}_{dev_type}_{idx:02d}_x{fleet_size}"
            else:
                dev_id = f"{scenario_level}_{dev_type}_{idx:03d}"
                p_min, p_max = tmpl.power_kw_range
                rated_kw = float(np.round(rng.uniform(p_min, p_max), 2))
            d_min, d_max = tmpl.duration_hours_range
            dur_h = int(rng.integers(d_min, d_max + 1))
            req_kwh = float(np.round(rated_kw * dur_h, 6))
            enabled = True if use_fleets else bool(rng.random() >= counts_cfg.disabled_probability)
            is_overnight = bool(rng.random() < (0.25 if use_fleets else tmpl.overnight_probability))

            if is_overnight:
                raw_overnight = [
                    h for h, ts in enumerate(timestamps) if ts.hour in _OVERNIGHT_CLOCK_HOURS
                ]
                if not tmpl.interruptible or len(raw_overnight) < dur_h:
                    allowed = _longest_contiguous_slice(raw_overnight)
                    if len(allowed) < dur_h:
                        allowed = list(range(0, min(24, max(dur_h + 3, 8))))
                else:
                    allowed = raw_overnight
            else:
                slack = int(rng.integers(6, 12) if use_fleets else rng.integers(2, 7))
                span = min(24, dur_h + slack)
                earliest = int(
                    rng.integers(0 if use_fleets else 5, max(1 if use_fleets else 6, 24 - span + 1))
                )
                allowed = list(range(earliest, earliest + span))

            earliest_step = allowed[0]
            deadline_step = allowed[-1] + 1
            earliest_dt = timestamps[earliest_step]
            deadline_dt = timestamps[deadline_step - 1] + timedelta(hours=1)

            orig_sched = _select_original_schedule(
                allowed_steps=allowed,
                duration=dur_h,
                interruptible=tmpl.interruptible,
                enabled=enabled,
                background_kw=background_kw,
                rng=rng,
            )

            devices.append(
                FlexibleDevice(
                    device_id=dev_id,
                    device_type=dev_type,
                    rated_power_kw=rated_kw,
                    required_energy_kwh=req_kwh,
                    required_duration_hours=dur_h,
                    earliest_start_time=earliest_dt,
                    completion_deadline=deadline_dt,
                    earliest_step=earliest_step,
                    deadline_step=deadline_step,
                    allowed_intervals=allowed,
                    interruptible=tmpl.interruptible,
                    is_overnight_window=is_overnight,
                    original_schedule=orig_sched,
                    enabled=enabled,
                    is_simulated=True,
                    constant_power_assumption=True,
                )
            )

    profiles, flex_kw, total_kw = compute_device_profiles_and_totals(background_kw, devices)
    enabled_devices = [d for d in devices if d.enabled]
    actual_rated_kw = float(sum(d.rated_power_kw for d in enabled_devices))
    actual_flex_kwh = float(sum(flex_kw))
    actual_total_kwh = float(sum(total_kw))
    actual_peak_share_pct = (actual_rated_kw / bg_peak_kw * 100.0) if bg_peak_kw > 0 else 0.0
    actual_energy_share_pct = (
        (actual_flex_kwh / actual_total_kwh * 100.0) if actual_total_kwh > 0 else 0.0
    )

    scenario_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_DNS,
            f"{forecast.run_id}|{scenario_level}|{fleet_mode}|{share_pct}|{seed}|{len(devices)}",
        )
    )
    if use_fleets:
        assumptions_note = (
            f"Community-scale aggregated fleets ({len(enabled_devices)} enabled blocks, "
            f"{actual_rated_kw / 1000.0:.2f} MW total rated power = {actual_peak_share_pct:.2f}% "
            f"of {bg_peak_kw / 1000.0:.2f} MW predicted background peak; "
            f"{actual_flex_kwh / 1000.0:.2f} MWh flexible energy = {actual_energy_share_pct:.2f}% "
            f"of {actual_total_kwh / 1000.0:.2f} MWh total demand). "
            f"Unit ratings: EV=7.4kW, Washer=2.2kW, Heater=4.5kW, Pump=15.0kW. "
            f"{cfg.simulation.constant_power_assumption_note}"
        )
    else:
        assumptions_note = (
            f"Reference {scenario_level} simulation ({len(enabled_devices)}/{len(devices)} enabled "
            f"devices, {actual_rated_kw:.1f} kW total rated power = {actual_peak_share_pct:.2f}% "
            f"of {bg_peak_kw / 1000.0:.2f} MW predicted background peak). "
            f"{cfg.simulation.constant_power_assumption_note}"
        )

    return FlexibleLoadScenario(
        scenario_id=scenario_id,
        run_id=forecast.run_id,
        dataset_id=forecast.dataset_id,
        model_version=forecast.model_version,
        scenario_level=scenario_level,
        random_seed=seed,
        forecast_origin=forecast.forecast_origin,
        horizon_hours=forecast.horizon_hours,
        timestamps=timestamps,
        is_simulated_devices=True,
        modeling_assumptions=assumptions_note,
        device_count=len(devices),
        enabled_device_count=sum(1 for d in devices if d.enabled),
        devices=devices,
        device_profiles=profiles,
        background_demand_kw=background_kw,
        flexible_demand_kw=flex_kw,
        original_total_demand_kw=total_kw,
        background_total_kwh=float(sum(background_kw)),
        flexible_total_kwh=float(sum(flex_kw)),
        original_total_kwh=float(sum(total_kw)),
        background_peak_kw=float(max(background_kw)),
        original_peak_kw=float(max(total_kw)),
    )
