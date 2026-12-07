"""Direct 24-hour multi-horizon XGBoost forecaster and leak-free evaluator."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from gridsmart.exceptions import DataValidationError, ProcessingError
from gridsmart.features.config import FeatureSettings
from gridsmart.features.schema import FeatureSchema
from gridsmart.forecasting.metrics import (
    ForecastMetricsSummary,
    compute_hourly_errors,
    compute_regression_metrics,
    compute_window_peak_and_daily_errors,
)

_CALENDAR_COLS = {
    "hour_of_day",
    "day_of_week",
    "month",
    "is_weekend",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
}


def _calendar_features_for_timestamps(
    ts_index: pd.DatetimeIndex, *, include_cyclical: bool
) -> dict[str, np.ndarray]:
    hours = ts_index.hour.to_numpy(dtype=np.int32)
    dows = ts_index.dayofweek.to_numpy(dtype=np.int32)
    months = ts_index.month.to_numpy(dtype=np.int32)
    weekends = (dows >= 5).astype(np.int32)
    out: dict[str, np.ndarray] = {
        "hour_of_day": hours,
        "day_of_week": dows,
        "month": months,
        "is_weekend": weekends,
    }
    if include_cyclical:
        out["hour_sin"] = np.sin(2.0 * np.pi * hours / 24.0)
        out["hour_cos"] = np.cos(2.0 * np.pi * hours / 24.0)
        out["dow_sin"] = np.sin(2.0 * np.pi * dows / 7.0)
        out["dow_cos"] = np.cos(2.0 * np.pi * dows / 7.0)
    return out


@dataclass
class DirectMultiHorizonXGBModel:
    """Train 24 independent horizon-specific XGBRegressor models using only < origin history."""

    model_name: str = "xgboost_direct_24h"
    horizon_hours: int = 24
    n_estimators: int = 250
    learning_rate: float = 0.05
    max_depth: int = 6
    subsample: float = 0.85
    colsample_bytree: float = 0.85
    reg_lambda: float = 1.0
    reg_alpha: float = 0.0
    random_seed: int = 42
    n_jobs: int = 1
    feature_names: list[str] = field(default_factory=list)
    estimators_: list[XGBRegressor] = field(default_factory=list)

    def fit_on_split(
        self,
        train_df: pd.DataFrame,
        *,
        feature_settings: FeatureSettings,
        feature_schema: FeatureSchema,
    ) -> DirectMultiHorizonXGBModel:
        """Fit H independent XGBRegressor models strictly inside train_df without crossing."""
        if train_df.empty:
            raise DataValidationError("Training DataFrame is empty")

        ts_col = feature_settings.dataset.timestamp_column
        target_col = feature_settings.dataset.target_column
        include_cyc = feature_settings.features.include_cyclical

        work = train_df.copy()
        work[ts_col] = pd.to_datetime(work[ts_col])
        work = work.sort_values(ts_col, kind="mergesort").reset_index(drop=True)

        self.feature_names = list(feature_schema.feature_names)
        non_cal_cols = [c for c in self.feature_names if c not in _CALENDAR_COLS]
        ts_series = work[ts_col]
        y_series = work[target_col].to_numpy(dtype=np.float64)

        self.estimators_ = []
        for k in range(self.horizon_hours):
            if k == 0:
                valid_idx = np.arange(len(work), dtype=np.int64)
            else:
                expected_ts = ts_series.iloc[:-k].reset_index(drop=True) + pd.Timedelta(hours=k)
                actual_future_ts = ts_series.iloc[k:].reset_index(drop=True)
                consecutive = (expected_ts == actual_future_ts).to_numpy()
                valid_idx = np.flatnonzero(consecutive)

            if len(valid_idx) == 0:
                raise DataValidationError(f"No valid training pairs for direct horizon step {k}")

            target_idx = valid_idx + k
            target_ts = pd.DatetimeIndex(ts_series.iloc[target_idx])
            cal_dict = _calendar_features_for_timestamps(target_ts, include_cyclical=include_cyc)

            x_k = work.iloc[valid_idx][non_cal_cols].copy().reset_index(drop=True)
            for col_name, col_vals in cal_dict.items():
                if col_name in self.feature_names:
                    x_k[col_name] = col_vals
            x_k = x_k[self.feature_names]
            y_k = y_series[target_idx]

            est = XGBRegressor(
                n_estimators=self.n_estimators,
                learning_rate=self.learning_rate,
                max_depth=self.max_depth,
                subsample=self.subsample,
                colsample_bytree=self.colsample_bytree,
                reg_lambda=self.reg_lambda,
                reg_alpha=self.reg_alpha,
                random_state=self.random_seed,
                n_jobs=self.n_jobs,
            )
            est.fit(x_k, y_k)
            self.estimators_.append(est)

        return self

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        """Predict horizon step 0 (origin step) when called via single-step interface."""
        if not self.estimators_:
            raise DataValidationError(f"Model {self.model_name} must be fitted before predict")
        return np.asarray(
            self.estimators_[0].predict(features[self.feature_names]), dtype=np.float64
        )

    def predict_horizon_step(self, features: pd.DataFrame, step_idx: int) -> np.ndarray:
        """Predict exact horizon step `step_idx` (0..horizon_hours-1)."""
        if not self.estimators_:
            raise DataValidationError(f"Model {self.model_name} must be fitted before predict")
        return np.asarray(
            self.estimators_[step_idx].predict(features[self.feature_names]), dtype=np.float64
        )


def walk_forward_direct_24h_forecast(
    model: DirectMultiHorizonXGBModel,
    *,
    history_df: pd.DataFrame,
    forecast_origins: list[pd.Timestamp],
    feature_settings: FeatureSettings,
    feature_schema: FeatureSchema,
    horizon_hours: int = 24,
) -> pd.DataFrame:
    """Run direct 24h walk-forward forecasts strictly reading history < each origin t0."""
    if not forecast_origins:
        raise ProcessingError("forecast_origins must not be empty")
    if horizon_hours != model.horizon_hours:
        raise DataValidationError(
            f"horizon_hours ({horizon_hours}) must match model.horizon_hours "
            f"({model.horizon_hours})"
        )

    ts_col = feature_settings.dataset.timestamp_column
    target_col = feature_settings.dataset.target_column
    max_lookback = feature_schema.max_lookback_hours
    include_cyc = feature_settings.features.include_cyclical

    work = history_df.copy()
    work[ts_col] = pd.to_datetime(work[ts_col])
    work = work.sort_values(ts_col, kind="mergesort").reset_index(drop=True)

    full_grid = pd.date_range(work[ts_col].min(), work[ts_col].max(), freq="1h")
    grid_df = work.set_index(ts_col).reindex(full_grid)
    ts_to_pos = {ts: i for i, ts in enumerate(full_grid)}

    target_arr = grid_df[target_col].to_numpy(dtype=np.float64)
    include_q = feature_settings.features.include_quality_lags
    if include_q:
        q_comp = grid_df["is_complete_hour"].astype(np.float64).to_numpy()
        q_ratio = grid_df["completeness_ratio"].astype(np.float64).to_numpy()
        q_imp = grid_df["imputed_cell_count"].astype(np.float64).to_numpy()
        q_dst = grid_df["dst_adjusted_intervals"].astype(np.float64).to_numpy()

    m = len(forecast_origins)
    hist_buf = np.full((m, max_lookback), np.nan, dtype=np.float64)
    q_comp_buf = np.ones((m, 24), dtype=np.float64)
    q_ratio_buf = np.ones((m, 24), dtype=np.float64)
    q_imp_buf = np.zeros((m, 24), dtype=np.float64)
    q_dst_buf = np.zeros((m, 24), dtype=np.float64)
    actual_targets = np.full((m, horizon_hours), np.nan, dtype=np.float64)

    for idx_m, origin in enumerate(forecast_origins):
        if origin not in ts_to_pos:
            raise DataValidationError(f"Forecast origin {origin} not found in hourly grid")
        p0 = ts_to_pos[origin]
        if p0 < max_lookback:
            raise DataValidationError(
                f"Origin {origin} lacks {max_lookback} hours of history (only {p0} available)"
            )
        if p0 + horizon_hours > len(full_grid):
            raise DataValidationError(f"Origin {origin} lacks {horizon_hours} future target rows")

        hist_slice = target_arr[p0 - max_lookback : p0]
        if not np.isfinite(hist_slice).all():
            raise DataValidationError(f"Historical window before {origin} contains NaN/inf")
        hist_buf[idx_m, :] = hist_slice
        actual_targets[idx_m, :] = target_arr[p0 : p0 + horizon_hours]

        if include_q:
            q_comp_buf[idx_m, :] = q_comp[p0 - 24 : p0]
            q_ratio_buf[idx_m, :] = q_ratio[p0 - 24 : p0]
            q_imp_buf[idx_m, :] = q_imp[p0 - 24 : p0]
            q_dst_buf[idx_m, :] = q_dst[p0 - 24 : p0]

    # Build origin historical feature table strictly from < origin buffers (shared across k=0..H-1)
    base_dict: dict[str, np.ndarray] = {}
    for lag in sorted(feature_settings.features.lag_hours):
        base_dict[f"lag_{lag}h"] = hist_buf[:, max_lookback - lag]

    for win in sorted(feature_settings.features.rolling_windows_hours):
        w_slice = hist_buf[:, max_lookback - win : max_lookback]
        base_dict[f"rolling_mean_{win}h"] = np.mean(w_slice, axis=1)
        base_dict[f"rolling_std_{win}h"] = np.std(w_slice, axis=1, ddof=1)
        base_dict[f"rolling_min_{win}h"] = np.min(w_slice, axis=1)
        base_dict[f"rolling_max_{win}h"] = np.max(w_slice, axis=1)

    if include_q:
        base_dict["lag_1h_is_complete_hour"] = q_comp_buf[:, 23].astype(np.int32)
        base_dict["lag_1h_completeness_ratio"] = q_ratio_buf[:, 23]
        base_dict["lag_1h_imputed_cell_count"] = q_imp_buf[:, 23].astype(np.int32)
        base_dict["lag_1h_dst_adjusted_intervals"] = q_dst_buf[:, 23].astype(np.int32)
        base_dict["rolling_24h_imputed_cells"] = np.sum(q_imp_buf, axis=1)
        base_dict["rolling_24h_complete_hours"] = np.sum(q_comp_buf, axis=1)

    predictions = np.empty((m, horizon_hours), dtype=np.float64)
    step_timestamps: list[pd.DatetimeIndex] = []

    for k in range(horizon_hours):
        step_ts = pd.DatetimeIndex([origin + pd.Timedelta(hours=k) for origin in forecast_origins])
        step_timestamps.append(step_ts)
        cal = _calendar_features_for_timestamps(step_ts, include_cyclical=include_cyc)
        step_dict = {**base_dict, **cal}
        x_step = pd.DataFrame(step_dict)[feature_schema.feature_names]
        predictions[:, k] = model.predict_horizon_step(x_step, k)

    records: list[dict[str, object]] = []
    for idx_m, origin in enumerate(forecast_origins):
        for k in range(horizon_hours):
            actual_val = float(actual_targets[idx_m, k])
            pred_val = float(predictions[idx_m, k])
            records.append(
                {
                    "model_name": model.model_name,
                    "forecast_origin": origin,
                    "horizon_step": k + 1,
                    "timestamp_start": step_timestamps[k][idx_m],
                    "actual_kw": actual_val,
                    "predicted_kw": pred_val,
                    "residual_kw": actual_val - pred_val,
                }
            )
    return pd.DataFrame.from_records(records)


def train_and_evaluate_direct_model(
    model: DirectMultiHorizonXGBModel,
    *,
    train_df: pd.DataFrame,
    history_df: pd.DataFrame,
    forecast_origins: list[pd.Timestamp],
    feature_settings: FeatureSettings,
    feature_schema: FeatureSchema,
    horizon_hours: int = 24,
) -> tuple[
    DirectMultiHorizonXGBModel,
    ForecastMetricsSummary,
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
]:
    """Train direct 24-horizon XGBoost strictly on train_df and evaluate on identical origins."""
    t_train_start = time.perf_counter()
    model.fit_on_split(train_df, feature_settings=feature_settings, feature_schema=feature_schema)
    train_time = time.perf_counter() - t_train_start

    t_inf_start = time.perf_counter()
    pred_df = walk_forward_direct_24h_forecast(
        model,
        history_df=history_df,
        forecast_origins=forecast_origins,
        feature_settings=feature_settings,
        feature_schema=feature_schema,
        horizon_hours=horizon_hours,
    )
    inf_time = time.perf_counter() - t_inf_start

    reg = compute_regression_metrics(
        pred_df["actual_kw"].to_numpy(), pred_df["predicted_kw"].to_numpy()
    )
    daily_df, peak_summary = compute_window_peak_and_daily_errors(
        pred_df, model_name=model.model_name, horizon_hours=horizon_hours
    )
    hourly_df = compute_hourly_errors(pred_df, model_name=model.model_name)

    summary = ForecastMetricsSummary(
        model_name=model.model_name,
        sample_count=int(len(pred_df)),
        window_count=int(peak_summary["window_count"]),
        mae_kw=float(reg["mae_kw"]),
        mse_kw2=float(reg["mse_kw2"]),
        rmse_kw=float(reg["rmse_kw"]),
        mape_pct=reg["mape_pct"],
        mape_status=str(reg["mape_status"]),
        wape_pct=reg["wape_pct"],
        wape_status=str(reg["wape_status"]),
        r2_score=reg["r2_score"],
        r2_status=str(reg["r2_status"]),
        mean_abs_peak_magnitude_error_kw=float(peak_summary["mean_abs_peak_magnitude_error_kw"]),
        mean_signed_peak_magnitude_error_kw=float(
            peak_summary["mean_signed_peak_magnitude_error_kw"]
        ),
        mean_peak_magnitude_pct_error=peak_summary["mean_peak_magnitude_pct_error"],
        peak_pct_status=str(peak_summary["peak_pct_status"]),
        mean_abs_peak_timing_error_hours=float(peak_summary["mean_abs_peak_timing_error_hours"]),
        exact_peak_hour_match_pct=float(peak_summary["exact_peak_hour_match_pct"]),
        training_time_seconds=round(float(train_time), 4),
        inference_time_seconds=round(float(inf_time), 4),
    )
    return model, summary, pred_df, daily_df, hourly_df
