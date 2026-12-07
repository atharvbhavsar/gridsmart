"""Validated Pydantic schemas for simulated flexible loads and community scenarios."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

DeviceType = Literal["ev_charger", "washing_machine", "water_heater", "water_pump"]
ScenarioLevel = Literal["low", "medium", "high"]


def is_contiguous_active_run(schedule: list[int]) -> bool:
    """Return True if all 1s in binary schedule form at most one contiguous block."""
    ones = [idx for idx, val in enumerate(schedule) if val == 1]
    if len(ones) <= 1:
        return True
    return all((ones[i + 1] - ones[i]) == 1 for i in range(len(ones) - 1))


class FlexibleDevice(BaseModel):
    """Single simulated flexible electrical asset with strict operational constraints."""

    device_id: str = Field(min_length=1)
    device_type: DeviceType
    rated_power_kw: float = Field(gt=0.0)
    required_energy_kwh: float = Field(gt=0.0)
    required_duration_hours: int = Field(ge=1, le=24)
    earliest_start_time: datetime
    completion_deadline: datetime
    earliest_step: int = Field(ge=0, le=23)
    deadline_step: int = Field(ge=1, le=24)
    allowed_intervals: list[int] = Field(min_length=1)
    interruptible: bool
    is_overnight_window: bool = False
    original_schedule: list[int] = Field(min_length=24, max_length=24)
    enabled: bool = True
    is_simulated: bool = True
    constant_power_assumption: bool = True

    @model_validator(mode="after")
    def _validate_constraints(self) -> FlexibleDevice:
        if self.completion_deadline <= self.earliest_start_time:
            raise ValueError("completion_deadline must be strictly after earliest_start_time")
        if self.deadline_step <= self.earliest_step:
            raise ValueError("deadline_step must be strictly greater than earliest_step")

        expected_kwh = self.rated_power_kw * float(self.required_duration_hours)
        if abs(self.required_energy_kwh - expected_kwh) > 1e-6:
            raise ValueError(
                f"required_energy_kwh ({self.required_energy_kwh}) must equal "
                f"rated_power_kw * required_duration_hours ({expected_kwh})"
            )

        if any(step < 0 or step >= 24 for step in self.allowed_intervals):
            raise ValueError("allowed_intervals entries must be in [0, 23]")
        if len(set(self.allowed_intervals)) != len(self.allowed_intervals):
            raise ValueError("allowed_intervals must not contain duplicate indices")
        if self.allowed_intervals != sorted(self.allowed_intervals):
            raise ValueError("allowed_intervals must be strictly sorted ascending")
        if any(val not in (0, 1) for val in self.original_schedule):
            raise ValueError("original_schedule values must be binary 0 or 1")

        active_steps = [idx for idx, val in enumerate(self.original_schedule) if val == 1]
        if not self.enabled:
            if active_steps:
                raise ValueError("Disabled device must have an all-zero original_schedule")
            return self

        if len(self.allowed_intervals) < self.required_duration_hours:
            raise ValueError(
                f"Device {self.device_id} allowed_intervals ({len(self.allowed_intervals)}) "
                f"< required_duration_hours ({self.required_duration_hours})"
            )

        if len(active_steps) != self.required_duration_hours:
            raise ValueError(
                f"Device {self.device_id} active slots ({len(active_steps)}) != "
                f"required_duration_hours ({self.required_duration_hours})"
            )
        allowed_set = set(self.allowed_intervals)
        if not set(active_steps).issubset(allowed_set):
            raise ValueError(
                f"Device {self.device_id} original_schedule places load outside allowed_intervals"
            )
        if not self.interruptible and not is_contiguous_active_run(self.original_schedule):
            raise ValueError(
                f"Non-interruptible device {self.device_id} has non-contiguous original_schedule"
            )
        return self


class DeviceDemandProfile(BaseModel):
    """Hourly power (kW) and energy (kWh) profile for a single simulated device."""

    device_id: str = Field(min_length=1)
    device_type: DeviceType
    enabled: bool
    hourly_kw: list[float] = Field(min_length=24, max_length=24)
    total_kwh: float = Field(ge=0.0)


class FlexibleLoadScenario(BaseModel):
    """Reproducible flexible-load scenario stacked cleanly on top of background forecast."""

    scenario_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    dataset_id: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    scenario_level: ScenarioLevel
    random_seed: int
    forecast_origin: datetime
    horizon_hours: int = Field(default=24, ge=24, le=24)
    timestamps: list[datetime] = Field(min_length=24, max_length=24)

    is_simulated_devices: bool = True
    modeling_assumptions: str = Field(min_length=1)
    device_count: int = Field(ge=1)
    enabled_device_count: int = Field(ge=0)

    devices: list[FlexibleDevice] = Field(min_length=1)
    device_profiles: list[DeviceDemandProfile] = Field(min_length=1)

    background_demand_kw: list[float] = Field(min_length=24, max_length=24)
    flexible_demand_kw: list[float] = Field(min_length=24, max_length=24)
    original_total_demand_kw: list[float] = Field(min_length=24, max_length=24)

    background_total_kwh: float = Field(ge=0.0)
    flexible_total_kwh: float = Field(ge=0.0)
    original_total_kwh: float = Field(ge=0.0)
    background_peak_kw: float = Field(ge=0.0)
    original_peak_kw: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _validate_no_double_counting(self) -> FlexibleLoadScenario:
        device_ids = [d.device_id for d in self.devices]
        if len(set(device_ids)) != len(device_ids):
            raise ValueError("Duplicate device_id found in scenario")
        if [p.device_id for p in self.device_profiles] != device_ids:
            raise ValueError("device_profiles ordering must match devices")

        for h in range(24):
            flex_sum = sum(p.hourly_kw[h] for p in self.device_profiles)
            if abs(flex_sum - self.flexible_demand_kw[h]) > 1e-6:
                raise ValueError(f"flexible_demand_kw mismatch at hour {h}")
            expected_tot = self.background_demand_kw[h] + self.flexible_demand_kw[h]
            if abs(expected_tot - self.original_total_demand_kw[h]) > 1e-6:
                raise ValueError(f"original_total_demand_kw double-counting/mismatch at hour {h}")
        return self
