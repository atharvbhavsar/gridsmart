"""Real-time 200-flat virtual smart-meter monitor, deviation detector, and dynamic MILP loop."""

from __future__ import annotations

import hashlib
import threading
import time
import uuid
from collections import deque
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sqlalchemy import Column, Float, Integer, MetaData, String, Table, Text, create_engine
from sqlalchemy.engine import Engine

from gridsmart.config import get_settings
from gridsmart.db import create_db_engine
from gridsmart.final_building.milp_optimizer import run_final_building_milp
from gridsmart.final_building.realtime_kafka import (
    KafkaMeterStream,
    MeterReadingEvent,
)
from gridsmart.logging import get_logger

if TYPE_CHECKING:
    from gridsmart.final_building.service import FinalBuildingService

logger = get_logger("final_building.realtime_monitor")


def _build_realtime_tables(md: MetaData) -> tuple[Table, Table, Table]:
    ticks = Table(
        "rt_building_ticks",
        md,
        Column("tick_id", String(64), primary_key=True),
        Column("timestamp_utc", String(64), nullable=False),
        Column("sim_date", String(16), nullable=False),
        Column("sim_hour", Integer, nullable=False),
        Column("current_kw", Float, nullable=False),
        Column("predicted_kw", Float, nullable=False),
        Column("expected_optimized_kw", Float, nullable=True),
        Column("diff_kw", Float, nullable=False),
        Column("diff_pct", Float, nullable=False),
        Column("is_unexpected_surge", Integer, nullable=False),
        Column("active_meters", Integer, nullable=False),
    )
    readings = Table(
        "rt_flat_readings",
        md,
        Column("event_id", String(64), primary_key=True),
        Column("tick_id", String(64), nullable=False, index=True),
        Column("flat_id", String(32), nullable=False, index=True),
        Column("flat_number", String(16), nullable=False),
        Column("timestamp_utc", String(64), nullable=False),
        Column("power_kw", Float, nullable=False),
        Column("energy_kwh", Float, nullable=False),
        Column("active_appliances", Integer, nullable=False),
        Column("is_simulated", Integer, nullable=False),
    )
    events = Table(
        "rt_deviation_events",
        md,
        Column("event_id", String(64), primary_key=True),
        Column("timestamp_utc", String(64), nullable=False),
        Column("sim_date", String(16), nullable=False),
        Column("sim_hour", Integer, nullable=False),
        Column("current_kw", Float, nullable=False),
        Column("predicted_kw", Float, nullable=False),
        Column("diff_kw", Float, nullable=False),
        Column("diff_pct", Float, nullable=False),
        Column("optimization_id", String(64), nullable=True),
        Column("appliances_rescheduled", Integer, nullable=False),
        Column("emails_sent", Integer, nullable=False),
        Column("summary", Text, nullable=False),
    )
    return ticks, readings, events


class RealtimeMonitoringManager:
    """Manages 200 virtual smart meters, Kafka streaming, deviation detection, and dynamic MILP."""

    def __init__(
        self,
        service: FinalBuildingService,
        *,
        interval_seconds: int = 2,
        pct_threshold: float = 15.0,
        abs_threshold_kw: float = 20.0,
        persistence_required: int = 2,
        cooldown_seconds: float = 30.0,
    ) -> None:
        self.service = service
        self.interval_seconds = interval_seconds
        self.pct_threshold = pct_threshold
        self.abs_threshold_kw = abs_threshold_kw
        self.persistence_required = persistence_required
        self.cooldown_seconds = cooldown_seconds

        self.kafka = KafkaMeterStream()
        self._lock = threading.RLock()
        self._running = False
        self._thread: threading.Thread | None = None

        self.sim_date = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")
        self.sim_hour = datetime.now(ZoneInfo("Asia/Kolkata")).hour
        self.forecast_reference_date: str | None = None
        self.forecast_target_date: str | None = None
        self.tick_count = 0
        self._consecutive_surges = 0
        self._last_opt_wall_ts = 0.0
        self._surge_ticks_remaining = 0
        self._surge_target_kw = 0.0
        self._lower_demand_ticks = 0

        self.optimization_status = "Monitoring (No re-optimization needed)"
        self.last_optimization: dict[str, Any] | None = None
        self.last_email_status: dict[str, Any] | None = None
        self._sent_schedule_sigs: set[str] = set()
        self.history: deque[dict[str, Any]] = deque(maxlen=60)
        self.latest_snapshot: dict[str, Any] | None = None
        self.latest_flat_readings: dict[str, dict[str, Any]] = {}
        self._flat_daily_kwh: dict[str, float] = {}

        # Forecast cache per date
        self._forecast_cache: dict[str, list[float]] = {}

        # Load static flat & appliance metadata once
        self._flats_df = self.service._df("flats", "flats_master.parquet").copy()
        self._apps_df = self.service._df("apps", "appliances_master.parquet").copy()
        self._flat_meta: dict[str, dict[str, Any]] = {
            str(r["Flat_ID"]): r for r in self._flats_df.to_dict(orient="records")
        }
        hflat_df = self.service._df("hflat", "hourly_flat_consumption.parquet")
        base_kwh_series = hflat_df.groupby("Flat_ID")["energy_kwh"].sum()
        self._flat_base_kwh: dict[str, float] = {
            str(k): round(float(v), 2) for k, v in base_kwh_series.items()
        }
        self._apps_by_flat: dict[str, list[dict[str, Any]]] = {}
        for rec in self._apps_df.to_dict(orient="records"):
            self._apps_by_flat.setdefault(str(rec["Flat_ID"]), []).append(rec)

        # Storage backend (PostgreSQL preferred, SQLite fallback)
        self.storage_backend, self._engine, self._tables = self._init_storage()

    def _init_storage(self) -> tuple[str, Engine, tuple[Table, Table, Table]]:
        md = MetaData()
        tables = _build_realtime_tables(md)
        try:
            pg_engine = create_db_engine(get_settings().database, connect_timeout=2)
            md.create_all(pg_engine)
            return "postgresql", pg_engine, tables
        except Exception as exc:
            logger.info("postgres_unavailable_using_sqlite_realtime", extra={"reason": str(exc)})
            db_path = self.service.cfg.paths.metadata_dir / "realtime_monitoring.db"
            db_path.parent.mkdir(parents=True, exist_ok=True)
            sq_engine = create_engine(f"sqlite:///{db_path}", future=True)
            md.create_all(sq_engine)
            return "sqlite_fallback", sq_engine, tables

    def _get_hourly_predicted_building(self, sim_date: str) -> list[float]:
        if sim_date not in self._forecast_cache:
            fc = self.service.generate_forecast(scope="building", forecast_date=sim_date)
            self._forecast_cache[sim_date] = [float(p["predicted_kw"]) for p in fc["predictions"]]
        return list(self._forecast_cache[sim_date])

    @staticmethod
    def _parse_hour(val: Any, default_h: int) -> int:
        try:
            s = str(val).strip()
            if ":" in s:
                return int(s.split(":")[0]) % 24
            return int(float(s)) % 24
        except Exception:
            return default_h

    def _simulate_flat_reading(
        self,
        flat_row: dict[str, Any],
        sim_date: str,
        sim_hour: int,
        tick_idx: int,
        surge_active: bool,
        lower_mode: bool,
        shifted_map: dict[str, dict[str, Any]],
        activity_scale: float = 1.0,
    ) -> MeterReadingEvent:
        fid = str(flat_row["Flat_ID"])
        fno = str(flat_row["Flat_Number"])
        mid = str(flat_row["Meter_ID"])
        apps = self._apps_by_flat.get(fid, [])

        # Deterministic per-flat, per-tick RNG
        seed_bytes = hashlib.sha256(f"{fid}:{sim_date}:{sim_hour}:{tick_idx}".encode()).digest()
        rng = np.random.default_rng(int.from_bytes(seed_bytes[:8], "little"))
        is_weekend = pd.Timestamp(sim_date).dayofweek >= 5
        occ = max(1, int(flat_row.get("Number_of_Occupants", 2)))

        total_kw = 0.0
        active_count = 0
        app_states: list[dict[str, Any]] = []

        for app in apps:
            did = str(app["Device_ID"])
            nm = str(app["Appliance_Name"])
            cat = str(app["Appliance_Category"])
            rated = float(app["Rated_Power_kW"])
            is_flex = bool(app["Is_Flexible"])

            rec = shifted_map.get(did)
            if rec and rec.get("was_shifted"):
                rec_slots = rec.get("recommended_slots", [sim_hour])
                active = sim_hour in rec_slots
                if active:
                    status = "Running"
                elif sim_hour > max(rec_slots):
                    status = "Completed"
                else:
                    status = "Rescheduled"
            elif not is_flex:
                # Realistic non-flexible operation by appliance type & time of day
                if nm == "Wi-Fi Router":
                    active = True
                elif nm == "Refrigerator":
                    active = bool(rng.random() < 0.55)
                elif "Light" in nm or "LED" in nm:
                    active = ((6 <= sim_hour <= 8) or (18 <= sim_hour <= 23)) and (
                        rng.random() < 0.7
                    )
                elif "Fan" in nm:
                    fan_prob = 0.45 if is_weekend else 0.38
                    active = (sim_hour >= 11 or sim_hour <= 6) and rng.random() < fan_prob
                elif "Air Conditioner" in nm or "AC" in cat:
                    ac_base = 0.22 if (13 <= sim_hour <= 23 or sim_hour <= 4) else 0.08
                    base_p = min(0.75, ac_base * activity_scale)
                    if lower_mode:
                        base_p *= 0.25
                    active = bool(rng.random() < base_p)
                elif "Television" in nm or "TV" in nm:
                    active = bool(
                        (18 <= sim_hour <= 23 or is_weekend)
                        and rng.random() < min(0.8, 0.35 * activity_scale)
                    )
                else:
                    active = bool(rng.random() < min(0.6, (0.08 + 0.015 * occ) * activity_scale))
                status = "Running" if active else "Idle"
            else:
                # Default flexible baseline window
                e_h = self._parse_hour(app.get("Earliest_Operating_Time"), 18)
                l_h = self._parse_hour(app.get("Latest_Completion_Time"), 23)
                if e_h <= l_h:
                    in_win = e_h <= sim_hour <= l_h
                else:
                    in_win = sim_hour >= e_h or sim_hour <= l_h
                active = bool(
                    in_win and not lower_mode and rng.random() < min(0.55, 0.14 * activity_scale)
                )
                status = "Running" if active else "Scheduled"

            # Controlled surge mode: activate additional AC / Geyser / EV Charger appliances
            surge_cats = ("Air Conditioner", "Water Heater", "Geyser", "EV Charger")
            if (
                surge_active
                and not active
                and any(k in nm or k in cat for k in surge_cats)
                and rng.random() < 0.72
            ):
                active = True
                status = "Running"

            if active:
                load_factor = float(rng.uniform(0.75, 0.95)) if not surge_active else 1.0
                total_kw += rated * load_factor
                active_count += 1

            app_states.append(
                {
                    "device_id": did,
                    "appliance_name": nm,
                    "category": cat,
                    "rated_power_kw": round(rated, 2),
                    "is_flexible": is_flex,
                    "status": status,
                    "active": active,
                }
            )

        # Small standby background load
        standby_kw = round(0.05 + 0.02 * occ + float(rng.uniform(0.0, 0.04)), 3)
        total_kw = round(max(0.05, total_kw + standby_kw), 3)
        energy_kwh = round(total_kw * (self.interval_seconds / 3600.0), 6)

        return MeterReadingEvent(
            event_id=f"evt-{uuid.uuid4().hex[:12]}",
            meter_id=mid,
            flat_id=fid,
            flat_number=fno,
            timestamp=datetime.now(UTC).isoformat(),
            power_kw=total_kw,
            interval_seconds=self.interval_seconds,
            energy_kwh=energy_kwh,
            active_appliances=active_count,
            meter_status="ACTIVE",
            source="VIRTUAL_SMART_METER",
            is_simulated=True,
            appliance_states=app_states,
        )

    def _persist_tick(
        self,
        tick_id: str,
        ts_iso: str,
        current_kw: float,
        predicted_kw: float,
        expected_opt_kw: float | None,
        diff_kw: float,
        diff_pct: float,
        is_surge: bool,
        events: list[MeterReadingEvent],
        dev_event: dict[str, Any] | None,
    ) -> None:
        t_ticks, t_readings, t_events = self._tables
        try:
            with self._engine.begin() as conn:
                conn.execute(
                    t_ticks.insert().values(
                        tick_id=tick_id,
                        timestamp_utc=ts_iso,
                        sim_date=self.sim_date,
                        sim_hour=self.sim_hour,
                        current_kw=current_kw,
                        predicted_kw=predicted_kw,
                        expected_optimized_kw=expected_opt_kw,
                        diff_kw=diff_kw,
                        diff_pct=diff_pct,
                        is_unexpected_surge=1 if is_surge else 0,
                        active_meters=len(events),
                    )
                )
                conn.execute(
                    t_readings.insert(),
                    [
                        {
                            "event_id": e.event_id,
                            "tick_id": tick_id,
                            "flat_id": e.flat_id,
                            "flat_number": e.flat_number,
                            "timestamp_utc": e.timestamp,
                            "power_kw": e.power_kw,
                            "energy_kwh": e.energy_kwh,
                            "active_appliances": e.active_appliances,
                            "is_simulated": 1 if e.is_simulated else 0,
                        }
                        for e in events
                    ],
                )
                if dev_event is not None:
                    conn.execute(t_events.insert().values(**dev_event))
        except Exception as exc:
            logger.warning("realtime_persist_failed", extra={"error": str(exc)})

    def _run_dynamic_milp_and_notify(
        self,
        *,
        current_kw: float,
        predicted_kw: float,
        diff_kw: float,
        diff_pct: float,
    ) -> dict[str, Any]:
        hourly_pred = self._get_hourly_predicted_building(self.sim_date)
        # Update remaining horizon forecast (current surge + modest short-term carryover)
        updated_hourly = list(hourly_pred)
        for offset, decay in enumerate((1.0, 0.12)):
            h_idx = self.sim_hour + offset
            if 0 <= h_idx < 24:
                updated_hourly[h_idx] = round(max(0.1, hourly_pred[h_idx] + diff_kw * decay), 3)

        # Protect appliances started at or before current hour; reschedule only future ones
        reqs_df = self.service._df("reqs", "flexible_requests.parquet").copy()
        prev_opt = self.last_optimization or self.service._last_opt
        prev_time_by_req: dict[str, str] = {}
        if prev_opt and prev_opt.get("forecast_date") == self.sim_date:
            for pr in prev_opt.get("device_recommendations", []):
                prev_time_by_req[str(pr["request_id"])] = str(
                    pr.get("recommended_time") or pr.get("original_time")
                )
        out = run_final_building_milp(
            forecast_date=self.sim_date,
            hourly_total_demand_kw=updated_hourly,
            requests_df=reqs_df,
            flats_df=self._flats_df,
            appliances_df=self._apps_df,
            min_start_hour=min(23, self.sim_hour + 1),
        )
        for rec in out.device_recommendations:
            rid = str(rec["request_id"])
            rec["earlier_optimized_time"] = prev_time_by_req.get(rid, rec["original_time"])

        opt_res = {
            "optimization_id": out.optimization_id,
            "forecast_date": out.forecast_date,
            "uses_simulated_future_schedules": False,
            "forecast_days_beyond_dataset": 0,
            "objective": "minimize_peak_demand_p_max",
            "status": out.status,
            "solve_time_seconds": out.solve_time_seconds,
            "is_valid": out.is_valid,
            "constraint_violations": out.constraint_violations,
            "original_peak_kw": out.original_peak_kw,
            "optimized_peak_kw": out.optimized_peak_kw,
            "peak_reduction_kw": out.peak_reduction_kw,
            "peak_reduction_pct": out.peak_reduction_pct,
            "total_energy_before_kwh": out.total_energy_before_kwh,
            "total_energy_after_kwh": out.total_energy_after_kwh,
            "energy_conserved": out.energy_conserved,
            "flexibility_level": out.flexibility_level,
            "flexibility_share_pct": out.flexibility_share_pct,
            "selected_flexible_energy_kwh": out.selected_flexible_energy_kwh,
            "total_daily_energy_kwh": out.total_daily_energy_kwh,
            "flats_with_schedule_changes": out.flats_with_schedule_changes,
            "appliances_considered": out.appliances_considered,
            "appliances_rescheduled": out.appliances_rescheduled,
            "appliances_unchanged": out.appliances_unchanged,
            "hourly_timestamps": out.hourly_timestamps,
            "fixed_background_kw": out.fixed_background_kw,
            "original_flexible_kw": out.original_flexible_kw,
            "optimized_flexible_kw": out.optimized_flexible_kw,
            "original_total_kw": out.original_total_kw,
            "optimized_total_kw": out.optimized_total_kw,
            "device_recommendations": out.device_recommendations,
            "allowed_email_recipients": self.service.preview_all_notifications().get(
                "recipients", []
            ),
            "is_synthetic": True,
            "triggered_by": "realtime_unexpected_demand",
            "trigger_diff_kw": round(diff_kw, 2),
            "trigger_diff_pct": round(diff_pct, 1),
        }
        self.service._last_opt = opt_res
        self.service._save_opt_run(opt_res)

        # Compute upcoming peak reduction (for hours > current_hour)
        next_h = min(23, self.sim_hour + 1)
        up_orig = max(out.original_total_kw[next_h:], default=out.original_peak_kw)
        up_opt = max(out.optimized_total_kw[next_h:], default=out.optimized_peak_kw)
        up_red = max(0.0, round(up_orig - up_opt, 2))
        up_pct = round((up_red / up_orig * 100.0), 2) if up_orig > 0 else 0.0
        opt_res["upcoming_original_peak_kw"] = round(up_orig, 2)
        opt_res["upcoming_optimized_peak_kw"] = round(up_opt, 2)
        opt_res["peak_reduction_kw"] = up_red
        opt_res["peak_reduction_pct"] = up_pct

        self.last_optimization = opt_res

        # Send dynamic-surge emails asynchronously so the 2s meter loop never blocks
        sig = "|".join(
            f"{r['flat_number']}:{r['appliance_name']}:{r['recommended_time']}"
            for r in out.device_recommendations[:10]
            if r.get("was_shifted")
        )
        if not (sig and sig in self._sent_schedule_sigs):
            self.last_email_status = {
                "status": "sending",
                "sent_count": 0,
                "duplicate_count": 0,
                "failed_count": 0,
                "recipients_targeted": 3,
                "timestamp_utc": datetime.now(UTC).isoformat(),
                "results": [],
            }

            def _send_async() -> None:
                try:
                    email_res = self.service.send_all_notifications(
                        allow_duplicate=False, is_dynamic_surge=True
                    )
                    if email_res.get("sent_count", 0) > 0 and sig:
                        self._sent_schedule_sigs.add(sig)
                    self.last_email_status = {
                        "status": email_res.get("status"),
                        "sent_count": email_res.get("sent_count", 0),
                        "duplicate_count": email_res.get("duplicate_count", 0),
                        "failed_count": email_res.get("failed_count", 0),
                        "recipients_targeted": email_res.get("recipients_targeted", 0),
                        "timestamp_utc": datetime.now(UTC).isoformat(),
                        "results": email_res.get("results", [])[:10],
                    }
                except Exception as exc:
                    logger.warning("async_email_dispatch_failed", extra={"error": str(exc)})

            threading.Thread(target=_send_async, name="gridsmart-async-email", daemon=True).start()

        self.kafka.publish_event(
            {
                "event_id": out.optimization_id,
                "type": "dynamic_optimization_completed",
                "sim_date": self.sim_date,
                "sim_hour": self.sim_hour,
                "current_kw": current_kw,
                "predicted_kw": predicted_kw,
                "optimized_peak_kw": out.optimized_peak_kw,
                "appliances_rescheduled": out.appliances_rescheduled,
                "emails_sent": (self.last_email_status or {}).get("sent_count", 0),
            }
        )
        return opt_res

    def get_availability(self, selected_date: str | None = None) -> dict[str, Any]:
        now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
        today_ist = now_ist.strftime("%Y-%m-%d")
        today_human = now_ist.strftime("%d %B %Y").lstrip("0")
        yesterday_dt = now_ist.date() - timedelta(days=1)
        yesterday_ist = yesterday_dt.strftime("%Y-%m-%d")
        if selected_date == today_ist and self.forecast_target_date != today_ist:
            self._get_hourly_predicted_building(today_ist)
            self.forecast_reference_date = yesterday_ist
            self.forecast_target_date = today_ist
        date_ok = selected_date is None or selected_date == today_ist
        available = date_ok and (self.forecast_target_date == today_ist)
        msg = (
            None
            if available
            else (
                f"Live monitoring is not available for the selected date. "
                f"Please select {today_human} in Demand Forecasting to monitor "
                "today's electricity demand."
            )
        )
        return {
            "available": available,
            "message": msg,
            "current_date_ist": today_ist,
            "selected_date": selected_date,
            "required_reference_date": yesterday_ist,
            "forecast_reference_date": self.forecast_reference_date,
            "forecast_target_date": self.forecast_target_date,
            "current_datetime_ist": now_ist.strftime("%d %b %Y, %I:%M:%S %p IST"),
        }

    def set_forecast_selection(self, reference_date: str, target_date: str) -> dict[str, Any]:
        with self._lock:
            self.forecast_reference_date = reference_date
            self.forecast_target_date = target_date
            now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
            self.sim_date = now_ist.strftime("%Y-%m-%d")
            self.sim_hour = now_ist.hour
            return self.get_availability()

    def step_tick(self) -> dict[str, Any]:
        """Generate 200 meter readings, stream via Kafka, detect deviation, and re-optimize."""
        with self._lock:
            now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
            self.sim_date = now_ist.strftime("%Y-%m-%d")
            self.sim_hour = now_ist.hour
            self.tick_count += 1
            tick_id = f"tick-{self.tick_count:06d}-{uuid.uuid4().hex[:6]}"
            ts_iso = datetime.now(UTC).isoformat()

            surge_active = self._surge_ticks_remaining > 0
            if surge_active:
                self._surge_ticks_remaining -= 1
            lower_mode = self._lower_demand_ticks > 0
            if lower_mode:
                self._lower_demand_ticks -= 1

            shifted_map: dict[str, dict[str, Any]] = {}
            opt_src = self.last_optimization or self.service._last_opt
            if opt_src and opt_src.get("forecast_date") == self.sim_date:
                for r in opt_src.get("device_recommendations", []):
                    if r.get("was_shifted"):
                        shifted_map[str(r["device_id"])] = r

            hourly_pred = self._get_hourly_predicted_building(self.sim_date)
            predicted_kw = round(hourly_pred[self.sim_hour], 2)
            activity_scale = float(np.clip(predicted_kw / 235.0, 0.55, 2.3))

            # 1. Produce 200 virtual smart-meter readings into Kafka
            for flat_row in self._flats_df.to_dict(orient="records"):
                evt = self._simulate_flat_reading(
                    flat_row=flat_row,
                    sim_date=self.sim_date,
                    sim_hour=self.sim_hour,
                    tick_idx=self.tick_count,
                    surge_active=surge_active,
                    lower_mode=lower_mode,
                    shifted_map=shifted_map,
                    activity_scale=activity_scale,
                )
                self.kafka.publish_reading(evt)
            self.kafka.flush()

            # 2. Consume validated readings from Kafka
            consumed = self.kafka.consume_readings(max_messages=250)
            if len(consumed) < len(self._flats_df):
                # Ensure full 200-flat coverage if Kafka consumer offset just subscribed
                by_fid = {e.flat_id: e for e in consumed}
                for flat_row in self._flats_df.to_dict(orient="records"):
                    fid = str(flat_row["Flat_ID"])
                    if fid not in by_fid:
                        by_fid[fid] = self._simulate_flat_reading(
                            flat_row=flat_row,
                            sim_date=self.sim_date,
                            sim_hour=self.sim_hour,
                            tick_idx=self.tick_count,
                            surge_active=surge_active,
                            lower_mode=lower_mode,
                            shifted_map=shifted_map,
                            activity_scale=activity_scale,
                        )
                consumed = list(by_fid.values())

            # 3. Aggregate building demand from exact sum of all 200 flats
            current_kw = round(sum(e.power_kw for e in consumed), 2)
            diff_kw = round(current_kw - predicted_kw, 2)
            diff_pct = round((diff_kw / max(1.0, predicted_kw)) * 100.0, 1)
            is_significant_surge = (
                diff_kw >= self.abs_threshold_kw and diff_pct >= self.pct_threshold
            )

            meters_summary: list[dict[str, Any]] = []
            for e in consumed:
                self._flat_daily_kwh[e.flat_id] = round(
                    self._flat_daily_kwh.get(e.flat_id, 0.0) + e.energy_kwh, 4
                )
                fmeta = self._flat_meta.get(e.flat_id, {})
                floor_no = int(fmeta.get("Floor_Number", 1))
                flat_max_kw = float(fmeta.get("Maximum_Allowed_Load_kW", 10.0))
                hval = int.from_bytes(
                    hashlib.sha256(f"{e.flat_id}:{self.tick_count}".encode()).digest()[:4],
                    "little",
                )
                voltage_v = round(230.0 + ((hval % 29) - 14) * 0.1, 1)
                frequency_hz = round(50.0 + (((hval >> 5) % 7) - 3) * 0.01, 2)
                power_factor = round(0.95 + (((hval >> 9) % 5) - 2) * 0.01, 2)
                current_a = round((e.power_kw * 1000.0) / (voltage_v * power_factor), 2)
                cumulative_kwh = round(
                    self._flat_base_kwh.get(e.flat_id, 0.0) + self._flat_daily_kwh[e.flat_id],
                    3,
                )
                is_contrib = bool(
                    is_significant_surge and e.power_kw >= max(2.5, flat_max_kw * 0.35)
                )
                reading_dict = {
                    "flat_id": e.flat_id,
                    "flat_number": e.flat_number,
                    "floor_number": floor_no,
                    "meter_id": e.meter_id,
                    "timestamp": e.timestamp,
                    "power_kw": e.power_kw,
                    "energy_kwh": e.energy_kwh,
                    "live_accumulated_kwh": self._flat_daily_kwh[e.flat_id],
                    "cumulative_kwh": cumulative_kwh,
                    "voltage_v": voltage_v,
                    "current_a": current_a,
                    "frequency_hz": frequency_hz,
                    "power_factor": power_factor,
                    "active_appliances": e.active_appliances,
                    "is_surge_contributor": is_contrib,
                    "meter_status": e.meter_status,
                    "appliance_states": e.appliance_states,
                    "source": e.source,
                    "is_simulated": True,
                }
                self.latest_flat_readings[e.flat_id] = reading_dict
                meters_summary.append(
                    {k: v for k, v in reading_dict.items() if k != "appliance_states"}
                )
            meters_summary.sort(key=lambda m: (-m["floor_number"], int(m["flat_number"])))

            # 4. Deviation detection & dynamic MILP re-optimization
            dev_event: dict[str, Any] | None = None

            if is_significant_surge:
                self._consecutive_surges += 1
                now_wall = time.time()
                in_cooldown = (now_wall - self._last_opt_wall_ts) < self.cooldown_seconds
                if self._consecutive_surges >= self.persistence_required and not in_cooldown:
                    self.optimization_status = "Re-optimizing (MILP + HiGHS)"
                    opt_out = self._run_dynamic_milp_and_notify(
                        current_kw=current_kw,
                        predicted_kw=predicted_kw,
                        diff_kw=diff_kw,
                        diff_pct=diff_pct,
                    )
                    self._last_opt_wall_ts = now_wall
                    self._consecutive_surges = 0
                    self.optimization_status = (
                        f"Re-optimized · {opt_out['appliances_rescheduled']} appliances shifted"
                    )
                    dev_event = {
                        "event_id": f"dev-{uuid.uuid4().hex[:10]}",
                        "timestamp_utc": ts_iso,
                        "sim_date": self.sim_date,
                        "sim_hour": self.sim_hour,
                        "current_kw": current_kw,
                        "predicted_kw": predicted_kw,
                        "diff_kw": diff_kw,
                        "diff_pct": diff_pct,
                        "optimization_id": opt_out["optimization_id"],
                        "appliances_rescheduled": int(opt_out["appliances_rescheduled"]),
                        "emails_sent": int((self.last_email_status or {}).get("sent_count", 0)),
                        "summary": (
                            f"Unexpected surge +{diff_kw:.1f} kW (+{diff_pct:.1f}%) "
                            "triggered MILP."
                        ),
                    }
                elif in_cooldown:
                    self.optimization_status = "Surge detected (Cooldown active)"
                else:
                    self.optimization_status = (
                        f"Surge detected ({self._consecutive_surges}/{self.persistence_required})"
                    )
            else:
                self._consecutive_surges = 0
                if diff_kw < 0:
                    self.optimization_status = "Normal (Below predicted demand — monitoring)"
                else:
                    self.optimization_status = "Normal (Within threshold — monitoring)"

            expected_opt_kw: float | None = None
            opt_cur = self.last_optimization or self.service._last_opt
            if opt_cur and opt_cur.get("forecast_date") == self.sim_date:
                opt_series = opt_cur.get("optimized_total_kw", [])
                if 0 <= self.sim_hour < len(opt_series):
                    expected_opt_kw = round(float(opt_series[self.sim_hour]), 2)

            point = {
                "tick": self.tick_count,
                "time_label": datetime.now().strftime("%H:%M:%S"),
                "timestamp_utc": ts_iso,
                "sim_hour": f"{self.sim_hour:02d}:00",
                "current_kw": current_kw,
                "predicted_kw": predicted_kw,
                "expected_optimized_kw": expected_opt_kw,
                "unexpected_surge_kw": current_kw if is_significant_surge else None,
                "diff_kw": diff_kw,
                "diff_pct": diff_pct,
                "is_unexpected_surge": is_significant_surge,
            }
            self.history.append(point)

            self._persist_tick(
                tick_id=tick_id,
                ts_iso=ts_iso,
                current_kw=current_kw,
                predicted_kw=predicted_kw,
                expected_opt_kw=expected_opt_kw,
                diff_kw=diff_kw,
                diff_pct=diff_pct,
                is_surge=is_significant_surge,
                events=consumed,
                dev_event=dev_event,
            )

            shifted_recs = []
            if opt_cur:
                shifted_recs = [
                    {
                        "request_id": r["request_id"],
                        "flat_id": r["flat_id"],
                        "flat_number": r["flat_number"],
                        "appliance_name": r["appliance_name"],
                        "power_kw": r["power_kw"],
                        "original_time": r["original_time"],
                        "earlier_optimized_time": r.get(
                            "earlier_optimized_time", r["original_time"]
                        ),
                        "recommended_time": r["recommended_time"],
                    }
                    for r in opt_cur.get("device_recommendations", [])
                    if r.get("was_shifted")
                ][:20]

            avail = self.get_availability()
            snapshot = {
                "is_simulated": True,
                "source": "VIRTUAL_SMART_METER",
                "transport_mode": self.kafka.transport_mode,
                "storage_backend": self.storage_backend,
                "running": self._running,
                "interval_seconds": self.interval_seconds,
                "tick": self.tick_count,
                "sim_date": self.sim_date,
                "sim_hour": f"{self.sim_hour:02d}:00",
                "monitoring_time": point["time_label"],
                "current_datetime_ist": avail["current_datetime_ist"],
                "live_available": avail["available"],
                "availability_message": avail["message"],
                "forecast_reference_date": self.forecast_reference_date,
                "forecast_target_date": self.forecast_target_date,
                "active_meters": len(consumed),
                "current_kw": current_kw,
                "predicted_kw": predicted_kw,
                "expected_optimized_kw": expected_opt_kw,
                "diff_kw": diff_kw,
                "diff_pct": diff_pct,
                "is_unexpected_surge": is_significant_surge,
                "optimization_status": self.optimization_status,
                "last_optimization": (
                    {
                        "optimization_id": opt_cur.get("optimization_id"),
                        "original_peak_kw": opt_cur.get("original_peak_kw"),
                        "optimized_peak_kw": opt_cur.get("optimized_peak_kw"),
                        "peak_reduction_kw": opt_cur.get("peak_reduction_kw"),
                        "peak_reduction_pct": opt_cur.get("peak_reduction_pct"),
                        "appliances_rescheduled": opt_cur.get("appliances_rescheduled"),
                        "flats_with_schedule_changes": opt_cur.get("flats_with_schedule_changes"),
                    }
                    if opt_cur
                    else None
                ),
                "latest_recommendations": shifted_recs,
                "email_status": self.last_email_status,
                "history": list(self.history),
                "meters": meters_summary,
            }
            self.latest_snapshot = snapshot
            return snapshot

    def get_resident_live_payload(self, flat_id: str) -> dict[str, Any]:
        with self._lock:
            snap = self.latest_snapshot or self.step_tick()
            flat_reading = self.latest_flat_readings.get(flat_id)
            opt_cur = self.last_optimization or self.service._last_opt
            flat_recs = []
            if opt_cur:
                flat_recs = [
                    r
                    for r in opt_cur.get("device_recommendations", [])
                    if r.get("flat_id") == flat_id and r.get("was_shifted")
                ]
            return {
                "is_simulated": True,
                "source": "VIRTUAL_SMART_METER",
                "monitoring_time": snap["monitoring_time"],
                "sim_date": snap["sim_date"],
                "sim_hour": snap["sim_hour"],
                "optimization_status": snap["optimization_status"],
                "flat_reading": flat_reading,
                "recommendations": flat_recs,
                "email_status": snap["email_status"],
            }

    def refresh_flat_appliances(self, flat_id: str, overrides: list[dict[str, Any]]) -> None:
        ovr_map = {str(x["device_id"]): x for x in overrides}
        with self._lock:
            for app in self._apps_by_flat.get(flat_id, []):
                ovr = ovr_map.get(str(app["Device_ID"]))
                if ovr:
                    app["Quantity"] = ovr["quantity"]
                    app["Rated_Power_kW"] = ovr["rated_power_kw"]
                    app["Typical_Daily_Operating_Hours"] = ovr["typical_operating_hours"]
                    app["Is_Flexible"] = ovr["is_flexible"]

    def trigger_unexpected_surge(self, duration_ticks: int = 8) -> dict[str, Any]:
        with self._lock:
            self._surge_ticks_remaining = max(2, duration_ticks)
            self._lower_demand_ticks = 0
            self._last_opt_wall_ts = 0.0  # allow immediate demo re-optimization
            return {"status": "surge_scheduled", "duration_ticks": self._surge_ticks_remaining}

    def trigger_lower_demand_demo(self, duration_ticks: int = 4) -> dict[str, Any]:
        with self._lock:
            self._lower_demand_ticks = max(1, duration_ticks)
            self._surge_ticks_remaining = 0
            return {"status": "lower_demand_scheduled", "duration_ticks": self._lower_demand_ticks}

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._running:
                return {"running": True}
            self._running = True

            def _loop() -> None:
                while self._running:
                    try:
                        self.step_tick()
                    except Exception as exc:
                        logger.warning("realtime_loop_tick_error", extra={"error": str(exc)})
                    time.sleep(self.interval_seconds)

            self._thread = threading.Thread(
                target=_loop, name="gridsmart-realtime-meters", daemon=True
            )
            self._thread.start()
            return {"running": True}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._running = False
            return {"running": False}
