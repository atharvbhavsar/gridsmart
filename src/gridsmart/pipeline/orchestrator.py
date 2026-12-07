"""End-to-end orchestration separating offline model training from online replay."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, TypeVar

import pandas as pd
from backend.repositories import GridSmartRepository
from pydantic import BaseModel, Field
from sqlalchemy.engine import Engine

from gridsmart.exceptions import DatabaseConnectionError, DataValidationError
from gridsmart.features.config import load_feature_settings
from gridsmart.features.pipeline import run_feature_pipeline
from gridsmart.features.schema import FeatureSchema
from gridsmart.forecasting.config import load_forecasting_settings
from gridsmart.forecasting.db_store import save_forecast_response
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.forecasting.pipeline import run_forecasting_pipeline
from gridsmart.forecasting.schemas import ForecastResponse
from gridsmart.forecasting.tuning import run_tuning_and_evaluation_pipeline
from gridsmart.forecasting.tuning_config import load_tuning_settings
from gridsmart.ingestion.config import load_ingestion_settings
from gridsmart.ingestion.pipeline import run_ingestion
from gridsmart.logging import get_logger
from gridsmart.optimization.device_config import load_device_settings
from gridsmart.optimization.device_schemas import FlexibleLoadScenario
from gridsmart.optimization.device_simulator import generate_simulated_devices
from gridsmart.optimization.milp_config import load_optimization_settings
from gridsmart.optimization.milp_optimizer import optimize_peak_load
from gridsmart.optimization.milp_schemas import OptimizationResult
from gridsmart.optimization.optimization_store import save_optimization_run
from gridsmart.optimization.peak_config import load_peak_risk_settings
from gridsmart.optimization.peak_detection import analyze_forecast_peaks
from gridsmart.optimization.peak_schemas import PeakAnalysisResult
from gridsmart.optimization.peak_store import save_peak_analysis
from gridsmart.optimization.scenario_store import save_flexible_scenario
from gridsmart.pipeline.contracts import (
    PipelineExecutionReport,
    PipelineStepResult,
    RetryPolicy,
    build_registered_devices_scenario,
    execute_with_retry,
    validate_feature_model_compatibility,
    validate_optimization_traceability,
    validate_scenario_compatibility,
)
from gridsmart.processing.config import load_cleaning_settings
from gridsmart.processing.db_loader import load_from_report_files
from gridsmart.processing.pipeline import execute_cleaning_and_validation
from gridsmart.processing.transform_config import load_transformation_settings
from gridsmart.processing.transformer import run_transformation_pipeline
from gridsmart.profiling.config import load_profiling_settings
from gridsmart.profiling.pipeline import run_profiling_pipeline

logger = get_logger("pipeline.orchestrator")
T = TypeVar("T")


class OfflinePipelineConfig(BaseModel):
    """Configuration bundle for offline data preparation, training, and model selection."""

    ingestion_config_yaml: Path = Path("configs/ingestion.yaml")
    profiling_config_yaml: Path = Path("configs/profiling.yaml")
    cleaning_config_yaml: Path = Path("configs/cleaning.yaml")
    transformation_config_yaml: Path = Path("configs/transformation.yaml")
    features_config_yaml: Path = Path("configs/features.yaml")
    forecasting_config_yaml: Path = Path("configs/forecasting.yaml")
    tuning_config_yaml: Path = Path("configs/tuning.yaml")
    run_ingestion_step: bool = True
    run_model_comparison_step: bool = False
    force_download: bool = False
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)


class OnlineReplayConfig(BaseModel):
    """Configuration bundle for deterministic 24h forecast -> peaks -> MILP execution."""

    forecast_origin: datetime
    dataset_id: str | None = None
    execution_mode: Literal["historical_replay", "scheduled_forecast"] = "historical_replay"
    engine_config_yaml: Path = Path("configs/engine.yaml")
    peak_config_yaml: Path = Path("configs/peak_risk.yaml")
    devices_config_yaml: Path = Path("configs/devices.yaml")
    optimization_config_yaml: Path = Path("configs/optimization.yaml")
    scenario_level: Literal["low", "medium", "high"] = "medium"
    use_registered_devices: bool = False
    hard_capacity_kw: float | None = Field(default=None, gt=0.0)
    simulated_capacity_kw: float | None = Field(default=None, gt=0.0)
    seed: int | None = None
    expected_model_version: str | None = None
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)


@dataclass(frozen=True)
class OnlineWorkflowOutputs:
    """Complete typed artifacts and execution ledger produced by an online run."""

    execution_report: PipelineExecutionReport
    forecast: ForecastResponse
    peak_analysis: PeakAnalysisResult
    scenario: FlexibleLoadScenario
    optimization: OptimizationResult
    report_json_path: Path | None = None
    report_md_path: Path | None = None


def _run_timed_step(
    *,
    step_name: str,
    fn: Callable[[], tuple[T, dict[str, Any]]],
    retry_policy: RetryPolicy,
    recoverable_exceptions: tuple[type[BaseException], ...] = (),
) -> tuple[T, PipelineStepResult]:
    started_at = datetime.now(UTC)
    t0 = time.perf_counter()
    attempts = 1

    def _wrapped() -> tuple[T, dict[str, Any]]:
        return fn()

    try:
        if recoverable_exceptions:
            (value, details), attempts = execute_with_retry(
                _wrapped,
                policy=retry_policy,
                operation_name=step_name,
                recoverable_exceptions=recoverable_exceptions,
                logger=logger,
            )
        else:
            value, details = _wrapped()
    except Exception as exc:
        finished_at = datetime.now(UTC)
        step = PipelineStepResult(
            step_name=step_name,
            status="failed",
            attempts=attempts,
            duration_seconds=round(time.perf_counter() - t0, 4),
            started_at_utc=started_at,
            finished_at_utc=finished_at,
            error_type=type(exc).__name__,
            error_message=str(exc),
        )
        raise _StepExecutionError(step=step, cause=exc) from exc

    finished_at = datetime.now(UTC)
    return value, PipelineStepResult(
        step_name=step_name,
        status="completed",
        attempts=attempts,
        duration_seconds=round(time.perf_counter() - t0, 4),
        started_at_utc=started_at,
        finished_at_utc=finished_at,
        details=details,
    )


class _StepExecutionError(RuntimeError):
    def __init__(self, *, step: PipelineStepResult, cause: Exception) -> None:
        super().__init__(str(cause))
        self.step = step
        self.cause = cause


def _append_skipped_steps(
    completed_steps: list[PipelineStepResult],
    failed_step: PipelineStepResult,
    all_step_names: list[str],
) -> list[PipelineStepResult]:
    out = [*completed_steps, failed_step]
    seen = {s.step_name for s in out}
    now_utc = datetime.now(UTC)
    for name in all_step_names:
        if name not in seen:
            out.append(
                PipelineStepResult(
                    step_name=name,
                    status="skipped",
                    attempts=0,
                    duration_seconds=0.0,
                    started_at_utc=now_utc,
                    finished_at_utc=now_utc,
                )
            )
    return out


def _write_report_json(path: Path | None, report: PipelineExecutionReport) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2), encoding="utf-8")


def _format_online_markdown(outputs: OnlineWorkflowOutputs) -> str:
    fc = outputs.forecast
    pk = outputs.peak_analysis
    opt = outputs.optimization
    rep = outputs.execution_report
    lines = [
        f"# GridSmart End-to-End Integration Report (`{rep.execution_id}`)",
        "",
        f"- **Overall Status:** `{rep.overall_status}`",
        f"- **Contract Version:** `{rep.contract_version}`",
        f"- **Dataset ID:** `{fc.dataset_id}`",
        f"- **Model Version:** `{fc.model_version}` "
        f"(`{fc.model_family}`, `{fc.forecast_strategy}`)",
        f"- **Forecast Run ID:** `{fc.run_id}` (origin: `{fc.forecast_origin}`)",
        f"- **Peak Analysis ID:** `{pk.analysis_id}` (overall risk: `{pk.overall_risk_level}`)",
        f"- **Scenario ID:** `{outputs.scenario.scenario_id}` "
        f"(`{outputs.scenario.scenario_level}`, devices={outputs.scenario.device_count})",
        f"- **Optimization ID:** `{opt.optimization_id}` "
        f"(solver=`{opt.diagnostics.solver_name}`, status=`{opt.status}`, "
        f"valid=`{opt.is_valid_schedule}`)",
        "",
        "## Headline Metrics",
        "",
        f"- Predicted 24h Peak: `{fc.summary_peak_kw:,.2f} kW` "
        f"(24h energy: `{fc.summary_total_kwh:,.2f} kWh`)",
        f"- Load Factor: `{pk.load_factor:.4f}`"
        if pk.load_factor is not None
        else "- Load Factor: `N/A`",
        f"- Original Total Peak (with flexible devices): `{opt.original_peak_kw:,.2f} kW`",
        (
            f"- MILP Optimized Peak: `{opt.optimized_peak_kw:,.2f} kW` "
            f"(reduction `{opt.peak_reduction_kw:,.2f} kW` / `{opt.peak_reduction_pct:.2f}%`)"
            if opt.optimized_peak_kw is not None and opt.peak_reduction_kw is not None
            else f"- MILP Optimized Peak: `N/A` (`{opt.status}`)"
        ),
        f"- Energy Conservation Preserved: `{opt.flexible_energy_preserved}`",
        "",
        "## Executed Stages",
        "",
        "| Stage | Status | Attempts | Duration (s) |",
        "| :--- | :--- | ---: | ---: |",
    ]
    for st in rep.steps:
        lines.append(
            f"| `{st.step_name}` | `{st.status}` | {st.attempts} | {st.duration_seconds:.4f} |"
        )
    return "\n".join(lines) + "\n"


def run_offline_pipeline(
    cfg: OfflinePipelineConfig,
    *,
    db_engine: Engine | None = None,
    output_report_path: Path | None = None,
) -> PipelineExecutionReport:
    """Execute offline Stages 1-6 (ingest, profile, clean, transform/DB, features, train/freeze)."""
    exec_id = f"off-{uuid.uuid4()}"
    started_at = datetime.now(UTC)
    steps: list[PipelineStepResult] = []
    stage_names = [
        "ingest_raw_dataset",
        "profile_dataset",
        "clean_and_validate",
        "transform_and_store_hourly",
        "generate_features",
        "train_and_select_model",
    ]
    dataset_id: str | None = None
    feature_version: str | None = None
    model_version: str | None = None
    metrics: dict[str, Any] = {}
    artifacts: dict[str, str] = {}

    try:
        if cfg.run_ingestion_step:

            def _ingest() -> tuple[None, dict[str, Any]]:
                ing_res = run_ingestion(
                    load_ingestion_settings(cfg.ingestion_config_yaml),
                    force_download=cfg.force_download,
                )
                return None, {
                    "raw_file": str(ing_res.raw_file_path),
                    "row_count": ing_res.parse_report.row_count,
                    "customer_count": len(ing_res.parse_report.customer_ids),
                }

            _, step1 = _run_timed_step(
                step_name="ingest_raw_dataset", fn=_ingest, retry_policy=cfg.retry_policy
            )
            steps.append(step1)
        else:
            now_utc = datetime.now(UTC)
            steps.append(
                PipelineStepResult(
                    step_name="ingest_raw_dataset",
                    status="completed",
                    attempts=0,
                    duration_seconds=0.0,
                    started_at_utc=now_utc,
                    finished_at_utc=now_utc,
                    details={"skipped_by_config": True},
                )
            )

        def _profile() -> tuple[None, dict[str, Any]]:
            prof_res = run_profiling_pipeline(load_profiling_settings(cfg.profiling_config_yaml))
            return None, {"customer_selection": str(prof_res.customer_selection_path)}

        _, step2 = _run_timed_step(
            step_name="profile_dataset", fn=_profile, retry_policy=cfg.retry_policy
        )
        steps.append(step2)

        def _clean() -> tuple[None, dict[str, Any]]:
            clean_res = execute_cleaning_and_validation(
                load_cleaning_settings(cfg.cleaning_config_yaml)
            )
            return None, {
                "cleaned_path": str(clean_res.output_paths["cleaned_path"]),
                "accepted_rows": clean_res.artifacts.reconciliation.final_accepted_rows,
            }

        _, step3 = _run_timed_step(
            step_name="clean_and_validate", fn=_clean, retry_policy=cfg.retry_policy
        )
        steps.append(step3)

        def _transform() -> tuple[str, dict[str, Any]]:
            tx_settings = load_transformation_settings(cfg.transformation_config_yaml)
            tx_res = run_transformation_pipeline(tx_settings)
            ds_id = str(tx_res.dataset_metadata["dataset_id"])
            details: dict[str, Any] = {
                "dataset_id": ds_id,
                "hourly_rows": int(len(tx_res.hourly_df)),
                "hourly_parquet": str(tx_res.output_paths["hourly_parquet"]),
            }
            if db_engine is not None:
                load_summary, attempts = execute_with_retry(
                    lambda: load_from_report_files(db_engine, tx_res.output_paths["report_json"]),
                    policy=cfg.retry_policy,
                    operation_name="db_load_hourly_data",
                    recoverable_exceptions=(DatabaseConnectionError,),
                    logger=logger,
                )
                details["db_hourly_rows_verified"] = load_summary.db_hourly_rows_verified
                details["db_load_attempts"] = attempts
            return ds_id, details

        dataset_id, step4 = _run_timed_step(
            step_name="transform_and_store_hourly",
            fn=_transform,
            retry_policy=cfg.retry_policy,
        )
        steps.append(step4)
        artifacts["hourly_parquet"] = str(step4.details["hourly_parquet"])

        def _features() -> tuple[FeatureSchema, dict[str, Any]]:
            feat_res = run_feature_pipeline(load_feature_settings(cfg.features_config_yaml))
            return feat_res.schema, {
                "feature_version": feat_res.schema.feature_version,
                "train_rows": len(feat_res.train_df),
                "validation_rows": len(feat_res.validation_df),
                "test_rows": len(feat_res.test_df),
            }

        schema, step5 = _run_timed_step(
            step_name="generate_features", fn=_features, retry_policy=cfg.retry_policy
        )
        steps.append(step5)
        feature_version = schema.feature_version
        metrics["feature_count"] = len(schema.feature_names)

        def _train_and_select() -> tuple[str, dict[str, Any]]:
            if cfg.run_model_comparison_step:
                run_forecasting_pipeline(load_forecasting_settings(cfg.forecasting_config_yaml))
            tune_res = run_tuning_and_evaluation_pipeline(
                load_tuning_settings(cfg.tuning_config_yaml)
            )
            frozen = json.loads(tune_res.frozen_selection_json_path.read_text(encoding="utf-8"))
            card = json.loads(tune_res.model_card_json_path.read_text(encoding="utf-8"))
            validate_feature_model_compatibility(
                schema, frozen, model_card=card, expected_dataset_id=dataset_id
            )
            return tune_res.selected_trial_id, {
                "selected_trial_id": tune_res.selected_trial_id,
                "model_family": tune_res.selected_model_family,
                "final_model_path": str(tune_res.final_model_path),
                "model_card_path": str(tune_res.model_card_json_path),
                "test_wape_pct": card.get("test_metrics", {}).get("wape_pct"),
            }

        model_version, step6 = _run_timed_step(
            step_name="train_and_select_model",
            fn=_train_and_select,
            retry_policy=cfg.retry_policy,
        )
        steps.append(step6)
        artifacts["final_model_path"] = str(step6.details["final_model_path"])
        artifacts["model_card_path"] = str(step6.details["model_card_path"])
        metrics["test_wape_pct"] = step6.details.get("test_wape_pct")

        report = PipelineExecutionReport(
            execution_id=exec_id,
            mode="offline_training",
            overall_status="completed",
            dataset_id=dataset_id,
            feature_version=feature_version,
            model_version=model_version,
            steps=steps,
            metrics=metrics,
            artifacts=artifacts,
            started_at_utc=started_at,
            finished_at_utc=datetime.now(UTC),
        )
        _write_report_json(output_report_path, report)
        return report

    except _StepExecutionError as err:
        all_steps = _append_skipped_steps(steps, err.step, stage_names)
        failed_report = PipelineExecutionReport(
            execution_id=exec_id,
            mode="offline_training",
            overall_status="failed",
            dataset_id=dataset_id,
            feature_version=feature_version,
            model_version=model_version,
            steps=all_steps,
            metrics=metrics,
            artifacts=artifacts,
            started_at_utc=started_at,
            finished_at_utc=datetime.now(UTC),
            failed_step=err.step.step_name,
            error_message=err.step.error_message,
        )
        _write_report_json(output_report_path, failed_report)
        raise err.cause from err


def run_online_workflow(
    cfg: OnlineReplayConfig,
    *,
    db_engine: Engine,
    forecasting_engine: ForecastingEngine | None = None,
    output_dir: Path | None = None,
) -> OnlineWorkflowOutputs:
    """Execute online Stages 7-13 against DB storage and persisted model artifacts."""
    exec_id = f"onl-{uuid.uuid4()}"
    started_at = datetime.now(UTC)
    steps: list[PipelineStepResult] = []
    stage_names = [
        "validate_compatibility",
        "fetch_history_and_forecast",
        "detect_peaks",
        "prepare_flexible_scenario",
        "optimize_and_validate",
        "persist_reports",
    ]
    repo = GridSmartRepository(db_engine)
    dataset_id = cfg.dataset_id
    feature_version: str | None = None
    model_version: str | None = None
    forecast_run_id: str | None = None
    peak_analysis_id: str | None = None
    scenario_id: str | None = None
    optimization_id: str | None = None
    metrics: dict[str, Any] = {}
    artifacts: dict[str, str] = {}

    def _save_failed(err: _StepExecutionError) -> None:
        if output_dir is None:
            return
        all_steps = _append_skipped_steps(steps, err.step, stage_names)
        rep = PipelineExecutionReport(
            execution_id=exec_id,
            mode="online_replay",
            overall_status="failed",
            dataset_id=dataset_id,
            feature_version=feature_version,
            model_version=model_version,
            forecast_run_id=forecast_run_id,
            peak_analysis_id=peak_analysis_id,
            scenario_id=scenario_id,
            optimization_id=optimization_id,
            steps=all_steps,
            metrics=metrics,
            artifacts=artifacts,
            started_at_utc=started_at,
            finished_at_utc=datetime.now(UTC),
            failed_step=err.step.step_name,
            error_message=err.step.error_message,
        )
        _write_report_json(output_dir / f"pipeline_{exec_id}_failed.json", rep)

    try:

        def _validate_compat() -> tuple[ForecastingEngine, dict[str, Any]]:
            fc_eng = forecasting_engine or ForecastingEngine.from_config(cfg.engine_config_yaml)
            card_path = fc_eng.settings.model.model_dir / "model_card.json"
            card = json.loads(card_path.read_text(encoding="utf-8")) if card_path.exists() else None
            validate_feature_model_compatibility(
                fc_eng.feature_schema,
                fc_eng.frozen_selection,
                model_card=card,
                expected_dataset_id=cfg.dataset_id,
                expected_model_version=cfg.expected_model_version,
            )
            return fc_eng, {
                "dataset_id": fc_eng.feature_schema.dataset_id,
                "feature_version": fc_eng.feature_schema.feature_version,
                "model_version": fc_eng.model_version,
            }

        fc_engine, step1 = _run_timed_step(
            step_name="validate_compatibility",
            fn=_validate_compat,
            retry_policy=cfg.retry_policy,
        )
        steps.append(step1)
        dataset_id = dataset_id or fc_engine.feature_schema.dataset_id
        feature_version = fc_engine.feature_schema.feature_version
        model_version = fc_engine.model_version

        def _forecast_step() -> tuple[ForecastResponse, dict[str, Any]]:
            if dataset_id is None:
                raise DataValidationError("Resolved dataset_id must not be None")
            repo.ping()
            if not repo.dataset_exists(dataset_id):
                raise DataValidationError(f"Dataset '{dataset_id}' not found in database")
            lookback = fc_engine.feature_schema.max_lookback_hours
            rows = repo.fetch_lookback_window(
                dataset_id=dataset_id,
                forecast_origin=cfg.forecast_origin,
                lookback_hours=lookback,
            )
            if not rows:
                raise DataValidationError(
                    f"No lookback history available prior to {cfg.forecast_origin} "
                    f"for '{dataset_id}'"
                )
            hist_df = pd.DataFrame.from_records(rows)
            fc = fc_engine.predict_from_dataframe(
                hist_df,
                forecast_origin=cfg.forecast_origin,
                dataset_id=dataset_id,
                execution_mode=cfg.execution_mode,
            )
            save_forecast_response(db_engine, fc)
            return fc, {
                "run_id": fc.run_id,
                "summary_peak_kw": fc.summary_peak_kw,
                "summary_total_kwh": fc.summary_total_kwh,
            }

        forecast, step2 = _run_timed_step(
            step_name="fetch_history_and_forecast",
            fn=_forecast_step,
            retry_policy=cfg.retry_policy,
            recoverable_exceptions=(DatabaseConnectionError,),
        )
        steps.append(step2)
        forecast_run_id = forecast.run_id
        metrics["forecast_peak_kw"] = forecast.summary_peak_kw
        metrics["forecast_total_kwh"] = forecast.summary_total_kwh

        def _peak_step() -> tuple[PeakAnalysisResult, dict[str, Any]]:
            peak_cfg = load_peak_risk_settings(cfg.peak_config_yaml)
            if cfg.simulated_capacity_kw is not None:
                peak_cfg = peak_cfg.model_copy(
                    update={
                        "capacity": peak_cfg.capacity.model_copy(
                            update={"configured_capacity_kw": cfg.simulated_capacity_kw}
                        )
                    }
                )
            pk = analyze_forecast_peaks(forecast, peak_cfg)
            save_peak_analysis(db_engine, pk)
            return pk, {
                "analysis_id": pk.analysis_id,
                "overall_risk_level": pk.overall_risk_level,
                "load_factor": pk.load_factor,
            }

        peak_res, step3 = _run_timed_step(
            step_name="detect_peaks",
            fn=_peak_step,
            retry_policy=cfg.retry_policy,
            recoverable_exceptions=(DatabaseConnectionError,),
        )
        steps.append(step3)
        peak_analysis_id = peak_res.analysis_id
        metrics["overall_risk_level"] = peak_res.overall_risk_level

        def _scenario_step() -> tuple[FlexibleLoadScenario, dict[str, Any]]:
            dev_cfg = load_device_settings(cfg.devices_config_yaml)
            if cfg.use_registered_devices:
                _, registered = repo.list_devices(
                    dataset_id=forecast.dataset_id,
                    device_type=None,
                    enabled=None,
                    limit=500,
                    offset=0,
                )
                scen = build_registered_devices_scenario(
                    forecast,
                    registered,
                    dev_cfg,
                    scenario_level=cfg.scenario_level,
                    seed_override=cfg.seed,
                )
            else:
                scen = generate_simulated_devices(
                    forecast,
                    dev_cfg,
                    scenario_level=cfg.scenario_level,
                    seed_override=cfg.seed,
                )
                validate_scenario_compatibility(forecast, scen, require_same_forecast_run=True)
            save_flexible_scenario(db_engine, scen)
            return scen, {
                "scenario_id": scen.scenario_id,
                "device_count": scen.device_count,
                "enabled_device_count": scen.enabled_device_count,
            }

        scenario, step4 = _run_timed_step(
            step_name="prepare_flexible_scenario",
            fn=_scenario_step,
            retry_policy=cfg.retry_policy,
            recoverable_exceptions=(DatabaseConnectionError,),
        )
        steps.append(step4)
        scenario_id = scenario.scenario_id

        def _optimize_step() -> tuple[OptimizationResult, dict[str, Any]]:
            opt_cfg = load_optimization_settings(cfg.optimization_config_yaml)
            opt_res = optimize_peak_load(
                scenario, opt_cfg, hard_capacity_override_kw=cfg.hard_capacity_kw
            )
            validate_optimization_traceability(forecast, scenario, opt_res)
            save_optimization_run(db_engine, opt_res)
            if not opt_res.is_valid_schedule:
                raise DataValidationError(
                    f"Optimization failed to produce valid schedule: "
                    f"status={opt_res.status!r} ({opt_res.diagnostics.message})"
                )
            return opt_res, {
                "optimization_id": opt_res.optimization_id,
                "status": opt_res.status,
                "original_peak_kw": opt_res.original_peak_kw,
                "optimized_peak_kw": opt_res.optimized_peak_kw,
                "peak_reduction_kw": opt_res.peak_reduction_kw,
                "peak_reduction_pct": opt_res.peak_reduction_pct,
                "energy_preserved": opt_res.flexible_energy_preserved,
            }

        opt_result, step5 = _run_timed_step(
            step_name="optimize_and_validate",
            fn=_optimize_step,
            retry_policy=cfg.retry_policy,
            recoverable_exceptions=(DatabaseConnectionError,),
        )
        steps.append(step5)
        optimization_id = opt_result.optimization_id
        metrics["original_peak_kw"] = opt_result.original_peak_kw
        metrics["optimized_peak_kw"] = opt_result.optimized_peak_kw
        metrics["peak_reduction_kw"] = opt_result.peak_reduction_kw
        metrics["peak_reduction_pct"] = opt_result.peak_reduction_pct
        metrics["flexible_energy_preserved"] = opt_result.flexible_energy_preserved

        now_utc = datetime.now(UTC)
        step6 = PipelineStepResult(
            step_name="persist_reports",
            status="completed",
            attempts=1,
            duration_seconds=0.0,
            started_at_utc=now_utc,
            finished_at_utc=now_utc,
            details={"output_dir": str(output_dir) if output_dir else "in_memory_only"},
        )
        steps.append(step6)

        report = PipelineExecutionReport(
            execution_id=exec_id,
            mode="online_replay",
            overall_status="completed",
            dataset_id=dataset_id,
            feature_version=feature_version,
            model_version=model_version,
            forecast_run_id=forecast_run_id,
            peak_analysis_id=peak_analysis_id,
            scenario_id=scenario_id,
            optimization_id=optimization_id,
            steps=steps,
            metrics=metrics,
            artifacts=artifacts,
            started_at_utc=started_at,
            finished_at_utc=datetime.now(UTC),
        )
        outputs = OnlineWorkflowOutputs(
            execution_report=report,
            forecast=forecast,
            peak_analysis=peak_res,
            scenario=scenario,
            optimization=opt_result,
        )

        if output_dir is not None:
            output_dir.mkdir(parents=True, exist_ok=True)
            json_path = output_dir / "latest_integration_report.json"
            md_path = output_dir / "latest_integration_report.md"
            json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
            md_path.write_text(_format_online_markdown(outputs), encoding="utf-8")
            outputs = OnlineWorkflowOutputs(
                execution_report=report,
                forecast=forecast,
                peak_analysis=peak_res,
                scenario=scenario,
                optimization=opt_result,
                report_json_path=json_path,
                report_md_path=md_path,
            )
        return outputs

    except _StepExecutionError as err:
        _save_failed(err)
        raise err.cause from err
