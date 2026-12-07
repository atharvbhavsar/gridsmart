"""Forecasting model training, tuning, walk-forward validation, and 24h engine for GridSmart."""

from gridsmart.forecasting.breakdowns import (
    compute_day_type_errors,
    compute_horizon_errors,
    compute_seasonal_errors,
)
from gridsmart.forecasting.config import ForecastingSettings, load_forecasting_settings
from gridsmart.forecasting.db_store import fetch_forecast_run, save_forecast_response
from gridsmart.forecasting.direct import (
    DirectMultiHorizonXGBModel,
    train_and_evaluate_direct_model,
    walk_forward_direct_24h_forecast,
)
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.forecasting.engine_config import EngineSettings, load_engine_settings
from gridsmart.forecasting.evaluator import (
    extract_complete_daily_origins,
    train_and_evaluate_model,
    walk_forward_24h_forecast,
)
from gridsmart.forecasting.metrics import (
    ForecastMetricsSummary,
    compute_hourly_errors,
    compute_regression_metrics,
    compute_window_peak_and_daily_errors,
)
from gridsmart.forecasting.models import (
    ForecastModel,
    SeasonalNaiveModel,
    SklearnPipelineModel,
    build_candidate_models,
)
from gridsmart.forecasting.pipeline import ForecastingPipelineResult, run_forecasting_pipeline
from gridsmart.forecasting.schemas import (
    ForecastPoint,
    ForecastRequest,
    ForecastResponse,
    HistoricalHourlyPoint,
)
from gridsmart.forecasting.tuning import TuningPipelineResult, run_tuning_and_evaluation_pipeline
from gridsmart.forecasting.tuning_config import TuningSettings, load_tuning_settings
from gridsmart.forecasting.tuning_visualizations import generate_tuning_and_test_visualizations
from gridsmart.forecasting.visualizations import generate_forecast_visualizations

__all__ = [
    "DirectMultiHorizonXGBModel",
    "EngineSettings",
    "ForecastMetricsSummary",
    "ForecastModel",
    "ForecastPoint",
    "ForecastRequest",
    "ForecastResponse",
    "ForecastingEngine",
    "ForecastingPipelineResult",
    "ForecastingSettings",
    "HistoricalHourlyPoint",
    "SeasonalNaiveModel",
    "SklearnPipelineModel",
    "TuningPipelineResult",
    "TuningSettings",
    "build_candidate_models",
    "compute_day_type_errors",
    "compute_horizon_errors",
    "compute_hourly_errors",
    "compute_regression_metrics",
    "compute_seasonal_errors",
    "compute_window_peak_and_daily_errors",
    "extract_complete_daily_origins",
    "fetch_forecast_run",
    "generate_forecast_visualizations",
    "generate_tuning_and_test_visualizations",
    "load_engine_settings",
    "load_forecasting_settings",
    "load_tuning_settings",
    "run_forecasting_pipeline",
    "run_tuning_and_evaluation_pipeline",
    "save_forecast_response",
    "train_and_evaluate_direct_model",
    "train_and_evaluate_model",
    "walk_forward_24h_forecast",
    "walk_forward_direct_24h_forecast",
]
