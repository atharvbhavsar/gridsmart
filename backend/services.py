"""Business logic service layer connecting repository, forecasting, peaks, and MILP."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from backend.config import ApiSettings
from backend.repositories import GridSmartRepository
from backend.schemas import (
    CreateForecastRequest,
    CreateOptimizationRunRequest,
    DatasetListResponse,
    DeviceCreateRequest,
    DeviceListResponse,
    DeviceResponse,
    DeviceUpdateRequest,
    ForecastingMetricsResponse,
    HistoryListResponse,
    OptimizationMetricsResponse,
    OptimizationScheduleViewResponse,
    ReadyResponse,
    ReportContentResponse,
    TestPredictionsResponse,
)
from gridsmart.exceptions import DataValidationError, GridSmartError
from gridsmart.forecasting.db_store import fetch_forecast_run, save_forecast_response
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.forecasting.schemas import ForecastResponse
from gridsmart.optimization.device_config import load_device_settings
from gridsmart.optimization.device_schemas import FlexibleDevice, FlexibleLoadScenario
from gridsmart.optimization.device_simulator import generate_simulated_devices
from gridsmart.optimization.milp_config import load_optimization_settings
from gridsmart.optimization.milp_optimizer import optimize_peak_load, verify_solver_available
from gridsmart.optimization.milp_schemas import OptimizationResult
from gridsmart.optimization.optimization_store import fetch_optimization_run, save_optimization_run
from gridsmart.optimization.peak_config import load_peak_risk_settings
from gridsmart.optimization.peak_detection import analyze_forecast_peaks
from gridsmart.optimization.peak_schemas import PeakAnalysisResult
from gridsmart.optimization.peak_store import save_peak_analysis
from gridsmart.optimization.scenario_store import save_flexible_scenario
from gridsmart.pipeline.contracts import (
    build_registered_devices_scenario,
    validate_optimization_traceability,
    validate_scenario_compatibility,
)


class ApiNotFoundError(GridSmartError):
    """Requested resource was not found."""


class ApiConflictError(GridSmartError):
    """Conflicting duplicate resource or concurrent identical request."""


class ApiTooManyRequestsError(GridSmartError):
    """Bounded worker queue limit exceeded."""


class ApiTimeoutError(GridSmartError):
    """Optimization or inference job exceeded configured timeout."""


class ApiUnauthorizedError(GridSmartError):
    """Missing or invalid API authentication credentials."""


class GridSmartBackendService:
    """Orchestrates validated REST operations over GridSmart core engines and PostgreSQL."""

    def __init__(
        self,
        *,
        settings: ApiSettings,
        repository: GridSmartRepository,
        forecasting_engine: ForecastingEngine | None,
    ) -> None:
        self.settings = settings
        self.repo = repository
        self.forecasting_engine = forecasting_engine
        self._executor = ThreadPoolExecutor(
            max_workers=settings.execution.max_optimization_workers,
            thread_name_prefix="gridsmart-opt",
        )
        self._inflight_lock = threading.Lock()
        self._inflight_keys: set[str] = set()
        self._pending_count = 0

    def shutdown(self) -> None:
        """Release bounded executor pool cleanly on app shutdown."""
        self._executor.shutdown(wait=True)

    def check_readiness(self) -> tuple[bool, ReadyResponse]:
        checks: dict[str, str] = {}
        ready = True

        try:
            self.repo.ping()
            checks["database"] = "ok"
        except Exception as exc:
            checks["database"] = f"error: {exc}"
            ready = False

        if self.forecasting_engine is not None:
            checks["forecasting_engine"] = f"ok ({self.forecasting_engine.model_version})"
        else:
            checks["forecasting_engine"] = "error: forecasting engine not loaded"
            ready = False

        try:
            opt_cfg = load_optimization_settings(self.settings.paths.optimization_config_yaml)
            verify_solver_available(opt_cfg.solver)
            checks["milp_solver"] = f"ok ({opt_cfg.solver.name})"
        except Exception as exc:
            checks["milp_solver"] = f"error: {exc}"
            ready = False

        payload = ReadyResponse(status="ready" if ready else "not_ready", checks=checks)
        return ready, payload

    def list_datasets(self, *, limit: int, offset: int) -> DatasetListResponse:
        total, items = self.repo.list_datasets(limit=limit, offset=offset)
        return DatasetListResponse(total=total, limit=limit, offset=offset, items=items)

    def get_history(
        self,
        *,
        dataset_id: str | None,
        start_timestamp: datetime | None,
        end_timestamp: datetime | None,
        limit: int,
        offset: int,
    ) -> HistoryListResponse:
        ds_id = dataset_id or self.settings.execution.default_dataset_id
        if start_timestamp and end_timestamp and end_timestamp < start_timestamp:
            raise DataValidationError("end_timestamp must be >= start_timestamp")
        total, items = self.repo.query_history(
            dataset_id=ds_id,
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            limit=limit,
            offset=offset,
        )
        return HistoryListResponse(
            dataset_id=ds_id, total=total, limit=limit, offset=offset, items=items
        )

    def create_forecast(self, req: CreateForecastRequest) -> tuple[ForecastResponse, bool]:
        if self.forecasting_engine is None:
            raise ApiNotFoundError("Approved forecasting engine model artifacts are not loaded")

        ds_id = req.dataset_id or self.settings.execution.default_dataset_id
        if not self.repo.dataset_exists(ds_id):
            raise ApiNotFoundError(f"Dataset '{ds_id}' not found in database")

        if not req.force_recompute and req.historical_readings is None:
            existing_id = self.repo.find_forecast_run_by_origin(
                dataset_id=ds_id,
                model_version=self.forecasting_engine.model_version,
                forecast_origin=req.forecast_origin,
                execution_mode=req.execution_mode,
            )
            if existing_id is not None:
                existing = fetch_forecast_run(self.repo.engine, existing_id)
                if existing is not None:
                    return existing, False

        if req.historical_readings is not None:
            history_df = pd.DataFrame.from_records(
                [pt.model_dump() for pt in req.historical_readings]
            )
        else:
            lookback = self.forecasting_engine.feature_schema.max_lookback_hours
            rows = self.repo.fetch_lookback_window(
                dataset_id=ds_id,
                forecast_origin=req.forecast_origin,
                lookback_hours=lookback,
            )
            if not rows:
                raise DataValidationError(
                    f"No historical readings found before {req.forecast_origin} for dataset {ds_id}"
                )
            history_df = pd.DataFrame.from_records(rows)

        response = self.forecasting_engine.predict_from_dataframe(
            history_df,
            forecast_origin=req.forecast_origin,
            dataset_id=ds_id,
            execution_mode=req.execution_mode,
        )
        save_forecast_response(self.repo.engine, response)
        return response, True

    def get_forecast(self, run_id: str) -> ForecastResponse:
        res = fetch_forecast_run(self.repo.engine, run_id)
        if res is None:
            raise ApiNotFoundError(f"Forecast run '{run_id}' not found")
        return res

    def get_forecast_peaks(
        self, run_id: str, *, capacity_override_kw: float | None = None
    ) -> PeakAnalysisResult:
        forecast = self.get_forecast(run_id)
        peak_cfg = load_peak_risk_settings(self.settings.paths.peak_config_yaml)
        if capacity_override_kw is not None:
            peak_cfg = peak_cfg.model_copy(
                update={
                    "capacity": peak_cfg.capacity.model_copy(
                        update={"configured_capacity_kw": capacity_override_kw}
                    )
                }
            )
        result = analyze_forecast_peaks(forecast, peak_cfg)
        save_peak_analysis(self.repo.engine, result)
        return result

    def _validate_api_device_spec(
        self,
        *,
        device_id: str,
        device_type: Any,
        rated_power_kw: float,
        required_duration_hours: int,
        allowed_intervals: list[int],
        interruptible: bool,
        is_overnight_window: bool,
        original_schedule: list[int],
        enabled: bool,
    ) -> FlexibleDevice:
        sorted_allowed = sorted(allowed_intervals)
        earliest_step = sorted_allowed[0]
        deadline_step = sorted_allowed[-1] + 1
        ref_origin = datetime(2014, 1, 1, 0, 0, 0)
        try:
            return FlexibleDevice(
                device_id=device_id,
                device_type=device_type,
                rated_power_kw=rated_power_kw,
                required_energy_kwh=round(rated_power_kw * float(required_duration_hours), 6),
                required_duration_hours=required_duration_hours,
                earliest_start_time=ref_origin + timedelta(hours=earliest_step),
                completion_deadline=ref_origin + timedelta(hours=deadline_step),
                earliest_step=earliest_step,
                deadline_step=deadline_step,
                allowed_intervals=sorted_allowed,
                interruptible=interruptible,
                is_overnight_window=is_overnight_window,
                original_schedule=original_schedule,
                enabled=enabled,
                is_simulated=True,
                constant_power_assumption=True,
            )
        except Exception as exc:
            raise DataValidationError(f"Invalid flexible device specification: {exc}") from exc

    def list_devices(
        self,
        *,
        dataset_id: str | None,
        device_type: str | None,
        enabled: bool | None,
        limit: int,
        offset: int,
    ) -> DeviceListResponse:
        total, items = self.repo.list_devices(
            dataset_id=dataset_id,
            device_type=device_type,
            enabled=enabled,
            limit=limit,
            offset=offset,
        )
        return DeviceListResponse(total=total, limit=limit, offset=offset, items=items)

    def create_device(self, req: DeviceCreateRequest) -> DeviceResponse:
        ds_id = req.dataset_id or self.settings.execution.default_dataset_id
        if not self.repo.dataset_exists(ds_id):
            raise ApiNotFoundError(f"Dataset '{ds_id}' not found")
        if self.repo.get_device(req.device_id) is not None:
            raise ApiConflictError(f"Device '{req.device_id}' already exists")

        validated = self._validate_api_device_spec(
            device_id=req.device_id,
            device_type=req.device_type,
            rated_power_kw=req.rated_power_kw,
            required_duration_hours=req.required_duration_hours,
            allowed_intervals=req.allowed_intervals,
            interruptible=req.interruptible,
            is_overnight_window=req.is_overnight_window,
            original_schedule=req.original_schedule,
            enabled=req.enabled,
        )
        return self.repo.create_device(
            {
                "device_id": validated.device_id,
                "dataset_id": ds_id,
                "device_type": validated.device_type,
                "rated_power_kw": validated.rated_power_kw,
                "required_energy_kwh": validated.required_energy_kwh,
                "required_duration_hours": validated.required_duration_hours,
                "earliest_step": validated.earliest_step,
                "deadline_step": validated.deadline_step,
                "allowed_intervals_json": json.dumps(validated.allowed_intervals),
                "interruptible": validated.interruptible,
                "is_overnight_window": validated.is_overnight_window,
                "original_schedule_json": json.dumps(validated.original_schedule),
                "enabled": validated.enabled,
                "is_simulated": True,
            }
        )

    def update_device(self, device_id: str, req: DeviceUpdateRequest) -> DeviceResponse:
        existing = self.repo.get_device(device_id)
        if existing is None:
            raise ApiNotFoundError(f"Device '{device_id}' not found")

        merged_type = req.device_type if req.device_type is not None else existing.device_type
        merged_kw = (
            req.rated_power_kw if req.rated_power_kw is not None else existing.rated_power_kw
        )
        merged_dur = (
            req.required_duration_hours
            if req.required_duration_hours is not None
            else existing.required_duration_hours
        )
        merged_allowed = (
            req.allowed_intervals
            if req.allowed_intervals is not None
            else existing.allowed_intervals
        )
        merged_int = req.interruptible if req.interruptible is not None else existing.interruptible
        merged_night = (
            req.is_overnight_window
            if req.is_overnight_window is not None
            else existing.is_overnight_window
        )
        merged_sched = (
            req.original_schedule
            if req.original_schedule is not None
            else existing.original_schedule
        )
        merged_en = req.enabled if req.enabled is not None else existing.enabled

        validated = self._validate_api_device_spec(
            device_id=device_id,
            device_type=merged_type,
            rated_power_kw=merged_kw,
            required_duration_hours=merged_dur,
            allowed_intervals=merged_allowed,
            interruptible=merged_int,
            is_overnight_window=merged_night,
            original_schedule=merged_sched,
            enabled=merged_en,
        )
        updated = self.repo.update_device(
            device_id,
            {
                "device_type": validated.device_type,
                "rated_power_kw": validated.rated_power_kw,
                "required_energy_kwh": validated.required_energy_kwh,
                "required_duration_hours": validated.required_duration_hours,
                "earliest_step": validated.earliest_step,
                "deadline_step": validated.deadline_step,
                "allowed_intervals_json": json.dumps(validated.allowed_intervals),
                "interruptible": validated.interruptible,
                "is_overnight_window": validated.is_overnight_window,
                "original_schedule_json": json.dumps(validated.original_schedule),
                "enabled": validated.enabled,
            },
        )
        if updated is None:
            raise ApiNotFoundError(f"Device '{device_id}' not found")
        return updated

    def delete_device(self, device_id: str) -> None:
        if not self.repo.delete_device(device_id):
            raise ApiNotFoundError(f"Device '{device_id}' not found")

    def _build_scenario_for_optimization(
        self, forecast: ForecastResponse, req: CreateOptimizationRunRequest
    ) -> FlexibleLoadScenario:
        dev_cfg = load_device_settings(self.settings.paths.devices_config_yaml)
        if not req.use_registered_devices:
            return generate_simulated_devices(
                forecast,
                dev_cfg,
                scenario_level=req.scenario_level,
                seed_override=req.seed,
                fleet_mode=req.fleet_mode,
                target_flex_share_pct=req.target_flex_share_pct,
            )

        _, registered = self.repo.list_devices(
            dataset_id=forecast.dataset_id,
            device_type=None,
            enabled=None,
            limit=500,
            offset=0,
        )
        return build_registered_devices_scenario(
            forecast,
            registered,
            dev_cfg,
            scenario_level=req.scenario_level,
            seed_override=req.seed,
        )

    def create_optimization_run(self, req: CreateOptimizationRunRequest) -> OptimizationResult:
        forecast = self.get_forecast(req.forecast_run_id)
        dedup_key = (
            f"{req.forecast_run_id}|{req.scenario_level}|{req.use_registered_devices}|"
            f"{req.hard_capacity_kw}|{req.seed}"
        )

        with self._inflight_lock:
            if dedup_key in self._inflight_keys:
                raise ApiConflictError(
                    "Identical optimization request is already executing; retry shortly"
                )
            if self._pending_count >= self.settings.execution.max_pending_jobs:
                raise ApiTooManyRequestsError(
                    "Optimization job queue capacity exceeded; try again later"
                )
            self._inflight_keys.add(dedup_key)
            self._pending_count += 1

        try:
            scenario = self._build_scenario_for_optimization(forecast, req)
            validate_scenario_compatibility(forecast, scenario, require_same_forecast_run=True)
            opt_cfg = load_optimization_settings(self.settings.paths.optimization_config_yaml)
            save_flexible_scenario(self.repo.engine, scenario)

            fut = self._executor.submit(
                optimize_peak_load,
                scenario,
                opt_cfg,
                hard_capacity_override_kw=req.hard_capacity_kw,
            )
            try:
                result = fut.result(timeout=self.settings.execution.optimization_timeout_seconds)
            except FuturesTimeoutError as exc:
                fut.cancel()
                raise ApiTimeoutError("Optimization execution exceeded bounded timeout") from exc

            validate_optimization_traceability(forecast, scenario, result)
            save_optimization_run(self.repo.engine, result)
            return result
        finally:
            with self._inflight_lock:
                self._inflight_keys.discard(dedup_key)
                self._pending_count = max(0, self._pending_count - 1)

    def get_optimization_run(self, optimization_id: str) -> OptimizationResult:
        res = fetch_optimization_run(self.repo.engine, optimization_id)
        if res is None:
            raise ApiNotFoundError(f"Optimization run '{optimization_id}' not found")
        return res

    def get_optimization_schedule(self, optimization_id: str) -> OptimizationScheduleViewResponse:
        res = self.get_optimization_run(optimization_id)
        return OptimizationScheduleViewResponse(
            optimization_id=res.optimization_id,
            scenario_id=res.scenario_id,
            run_id=res.run_id,
            status=res.status,
            is_valid_schedule=res.is_valid_schedule,
            forecast_origin=res.forecast_origin,
            timestamps=res.timestamps,
            background_demand_kw=res.background_demand_kw,
            original_flexible_kw=res.original_flexible_kw,
            original_total_kw=res.original_total_kw,
            optimized_flexible_kw=res.optimized_flexible_kw,
            optimized_total_kw=res.optimized_total_kw,
            original_peak_kw=res.original_peak_kw,
            optimized_peak_kw=res.optimized_peak_kw,
            peak_reduction_kw=res.peak_reduction_kw,
            peak_reduction_pct=res.peak_reduction_pct,
            flexible_energy_preserved=res.flexible_energy_preserved,
            device_comparisons=res.device_comparisons,
        )

    def _read_csv_records(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            raise ApiNotFoundError(f"Metrics artifact not found: {path}")
        return pd.read_csv(path).to_dict(orient="records")

    def _read_optional_csv(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        return pd.read_csv(path).to_dict(orient="records")

    def get_forecasting_metrics(self) -> ForecastingMetricsResponse:
        rep_root = self.settings.paths.reports_root
        mod_root = self.settings.paths.models_root
        card_path = mod_root / "module_08" / "model_card.json"
        if not card_path.exists():
            raise ApiNotFoundError(f"Model card artifact not found: {card_path}")
        card_data = json.loads(card_path.read_text(encoding="utf-8"))
        val_models = self._read_csv_records(rep_root / "forecasting" / "model_comparison.csv")
        test_cmp = self._read_csv_records(rep_root / "tuning" / "test_model_comparison.csv")

        split_path = rep_root / "forecasting" / "dataset_split_summary.json"
        splits = json.loads(split_path.read_text(encoding="utf-8")) if split_path.exists() else {}
        if "test_period" in card_data:
            splits["test_rows"] = card_data["test_period"].get("rows")
            splits["test_windows"] = card_data["test_period"].get("windows")
            splits["test_start"] = card_data["test_period"].get("start")
            splits["test_end"] = card_data["test_period"].get("end")

        real_bench_path = rep_root / "tuning" / "real_data_benchmark.json"
        if real_bench_path.exists():
            splits["real_data_benchmark"] = json.loads(real_bench_path.read_text(encoding="utf-8"))

        train_hist_path = rep_root / "tuning" / "training_history.json"
        training_history = (
            json.loads(train_hist_path.read_text(encoding="utf-8"))
            if train_hist_path.exists()
            else {}
        )

        feature_count = (
            len(self.forecasting_engine.feature_schema.feature_names)
            if self.forecasting_engine is not None
            else None
        )
        frozen_sel = card_data.get("frozen_selection", {})
        test_metrics = card_data.get("test_metrics", {})
        training_metadata = {
            "model_version": frozen_sel.get("selected_trial_id")
            or card_data.get("selected_trial_id"),
            "model_family": frozen_sel.get("selected_model_family"),
            "forecast_strategy": frozen_sel.get("forecast_mode"),
            "feature_count": feature_count,
            "boosting_rounds": frozen_sel.get("hyperparameters", {}).get("n_estimators"),
            "training_time_seconds": test_metrics.get("training_time_seconds")
            or frozen_sel.get("validation_metrics", {}).get("training_time_seconds"),
            "inference_time_seconds": test_metrics.get("inference_time_seconds"),
            "training_status": "completed"
            if self.forecasting_engine is not None
            else "unavailable",
            "held_out_test_used_for_selection": frozen_sel.get(
                "held_out_test_used_for_selection", False
            ),
        }

        error_analysis = {
            "hourly": self._read_optional_csv(rep_root / "tuning" / "test_hourly_errors.csv"),
            "horizon": self._read_optional_csv(rep_root / "tuning" / "test_horizon_errors.csv"),
            "daytype": self._read_optional_csv(rep_root / "tuning" / "test_daytype_errors.csv"),
            "seasonal": self._read_optional_csv(rep_root / "tuning" / "test_seasonal_errors.csv"),
        }

        return ForecastingMetricsResponse(
            selected_model=card_data,
            validation_models=val_models,
            held_out_test_comparison=test_cmp,
            dataset_splits=splits,
            training_metadata=training_metadata,
            training_history=training_history,
            error_analysis=error_analysis,
        )

    def get_test_predictions(
        self, *, window: Literal["1d", "7d", "30d", "all"] = "7d"
    ) -> TestPredictionsResponse:
        rep_root = self.settings.paths.reports_root
        pred_path = rep_root / "tuning" / "test_predictions.csv"
        if not pred_path.exists():
            raise ApiNotFoundError(f"Test predictions artifact not found: {pred_path}")

        df = pd.read_csv(pred_path)
        if df.empty:
            raise ApiNotFoundError("Test predictions CSV is empty")

        available_models = set(df["model_name"].astype(str))
        card_path = self.settings.paths.models_root / "module_08" / "model_card.json"
        preferred_model: str | None = None
        if card_path.exists():
            try:
                card_json = json.loads(card_path.read_text(encoding="utf-8"))
                preferred_model = card_json.get("frozen_selection", {}).get(
                    "selected_trial_id"
                ) or card_json.get("selected_trial_id")
            except Exception:
                preferred_model = None
        model_name = (
            preferred_model
            if (preferred_model and preferred_model in available_models)
            else str(df["model_name"].iloc[0])
        )
        df = df[df["model_name"].astype(str) == model_name].copy()
        df["timestamp_start"] = pd.to_datetime(df["timestamp_start"])
        df = df.sort_values("timestamp_start").reset_index(drop=True)
        df["abs_error_kw"] = df["residual_kw"].abs()

        # Daily error breakdown across the full held-out test set
        df["date"] = df["timestamp_start"].dt.strftime("%Y-%m-%d")
        daily_rows: list[dict[str, Any]] = []
        for date_str, grp in df.groupby("date", sort=True):
            actual = grp["actual_kw"].to_numpy(dtype=np.float64)
            pred = grp["predicted_kw"].to_numpy(dtype=np.float64)
            denom = float(actual.sum())
            mae = float(np.mean(np.abs(actual - pred)))
            wape = float(np.sum(np.abs(actual - pred)) / denom * 100.0) if denom > 0 else None
            pk_mag_err = float(np.max(pred) - np.max(actual))
            pk_time_err = float(np.argmax(pred) - np.argmax(actual))
            daily_rows.append(
                {
                    "date": str(date_str),
                    "mae_kw": round(mae, 2),
                    "wape_pct": round(wape, 3) if wape is not None else None,
                    "peak_magnitude_error_kw": round(pk_mag_err, 2),
                    "peak_timing_error_hours": int(pk_time_err),
                }
            )

        # Residual histogram across all held-out points
        residuals = df["residual_kw"].to_numpy(dtype=np.float64)
        counts, edges = np.histogram(residuals, bins=15)
        hist_rows = [
            {
                "bin_label": f"{edges[i] / 1000:.0f}k..{edges[i + 1] / 1000:.0f}k",
                "bin_center_kw": round(float((edges[i] + edges[i + 1]) / 2.0), 1),
                "count": int(counts[i]),
            }
            for i in range(len(counts))
        ]

        limit_map = {"1d": 24, "7d": 168, "30d": 720, "all": len(df)}
        sliced = df.head(limit_map[window]).copy()
        sliced["timestamp_start"] = sliced["timestamp_start"].dt.strftime("%Y-%m-%dT%H:%M:%S")
        points = sliced[
            ["timestamp_start", "actual_kw", "predicted_kw", "residual_kw", "abs_error_kw"]
        ].to_dict(orient="records")

        return TestPredictionsResponse(
            model_name=model_name,
            total_points=len(df),
            window=window,
            points=points,
            daily_errors=daily_rows,
            residual_histogram=hist_rows,
        )

    def get_optimization_metrics(self) -> OptimizationMetricsResponse:
        rep_root = self.settings.paths.reports_root
        db_runs = self.repo.count_optimization_runs()
        by_method = self._read_csv_records(
            rep_root / "optimization_eval" / "summary_by_method_and_level.csv"
        )
        by_day = self._read_csv_records(rep_root / "optimization_eval" / "summary_by_day.csv")
        return OptimizationMetricsResponse(
            total_db_optimization_runs=db_runs,
            summary_by_method_and_level=by_method,
            summary_by_day=by_day,
        )

    def get_report(self, report_id: str) -> ReportContentResponse:
        if "/" in report_id or "\\" in report_id or ".." in report_id:
            raise DataValidationError("Invalid report identifier")

        rep_root = self.settings.paths.reports_root
        mod_root = self.settings.paths.models_root
        allowlisted: dict[str, tuple[str, Path, str]] = {
            "forecasting_evaluation": (
                "Module 07 Forecasting Evaluation Report",
                rep_root / "forecasting" / "forecasting_evaluation_report.md",
                "text/markdown",
            ),
            "tuning_comparison": (
                "Module 08 Model Tuning & Held-Out Test Comparison",
                rep_root / "tuning" / "model_comparison_report.md",
                "text/markdown",
            ),
            "model_card": (
                "Module 08 Approved Model Card",
                mod_root / "module_08" / "model_card.json",
                "application/json",
            ),
            "optimization_evaluation": (
                "Module 13 Optimization Evaluation Report",
                rep_root / "optimization_eval" / "optimization_evaluation_report.md",
                "text/markdown",
            ),
            "system_integration": (
                "Module 16 End-to-End Integration Report",
                rep_root / "integration" / "latest_integration_report.md",
                "text/markdown",
            ),
        }
        if report_id in allowlisted:
            title, target, ctype = allowlisted[report_id]
            if not target.exists():
                raise ApiNotFoundError(f"Report file missing for '{report_id}'")
            raw = target.read_text(encoding="utf-8")
            content: Any = json.loads(raw) if ctype == "application/json" else raw
            return ReportContentResponse(
                report_id=report_id, title=title, content_type=ctype, content=content
            )

        # Allow QA reports `module_01` .. `module_14` if strictly matching pattern
        if report_id.startswith("module_") and report_id[7:].isdigit():
            qa_path = rep_root / "testing" / f"{report_id}.md"
            if qa_path.exists():
                return ReportContentResponse(
                    report_id=report_id,
                    title=f"Independent QA Report — {report_id}",
                    content_type="text/markdown",
                    content=qa_path.read_text(encoding="utf-8"),
                )

        # Fallback: look up persisted optimization run or forecast run JSON by UUID
        opt = fetch_optimization_run(self.repo.engine, report_id)
        if opt is not None:
            return ReportContentResponse(
                report_id=report_id,
                title=f"Persisted Optimization Run {report_id}",
                content_type="application/json",
                content=opt.model_dump(mode="json"),
            )

        fc = fetch_forecast_run(self.repo.engine, report_id)
        if fc is not None:
            return ReportContentResponse(
                report_id=report_id,
                title=f"Persisted Forecast Run {report_id}",
                content_type="application/json",
                content=fc.model_dump(mode="json"),
            )

        raise ApiNotFoundError(f"Report or persisted run '{report_id}' not found")
