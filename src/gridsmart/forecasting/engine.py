"""Module 09 24-hour forecasting engine wrapping the frozen Module 08 model."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import joblib
import numpy as np
import pandas as pd

from gridsmart.exceptions import ConfigurationError, DataValidationError
from gridsmart.features.config import FeatureSettings, load_feature_settings
from gridsmart.features.schema import FeatureSchema
from gridsmart.forecasting.direct import DirectMultiHorizonXGBModel
from gridsmart.forecasting.engine_config import EngineSettings, load_engine_settings
from gridsmart.forecasting.models import ForecastModel
from gridsmart.forecasting.schemas import ForecastPoint, ForecastRequest, ForecastResponse
from gridsmart.ingestion.manifest import verify_sha256
from gridsmart.logging import get_logger

_SUPPORTED_STRATEGIES = {"recursive", "direct_multi_horizon", "seasonal_naive"}


def _calendar_arrays(step_ts: pd.DatetimeIndex, *, include_cyclical: bool) -> dict[str, np.ndarray]:
    hours = step_ts.hour.to_numpy(dtype=np.int32)
    dows = step_ts.dayofweek.to_numpy(dtype=np.int32)
    months = step_ts.month.to_numpy(dtype=np.int32)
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


class ForecastingEngine:
    """Reusable, deterministic 24-hour electricity demand forecasting engine."""

    def __init__(
        self,
        *,
        settings: EngineSettings,
        model: ForecastModel | DirectMultiHorizonXGBModel,
        frozen_selection: dict[str, Any],
        feature_schema: FeatureSchema,
        feature_settings: FeatureSettings,
    ) -> None:
        self.settings = settings
        self.model = model
        self.frozen_selection = frozen_selection
        self.feature_schema = feature_schema
        self.feature_settings = feature_settings
        self.model_version = str(frozen_selection["selected_trial_id"])
        self.model_family = str(frozen_selection["selected_model_family"])
        self.forecast_strategy = str(frozen_selection["forecast_mode"])
        self._logger = get_logger("forecasting.engine")

        if self.forecast_strategy not in _SUPPORTED_STRATEGIES:
            raise ConfigurationError(f"Unsupported forecast strategy: {self.forecast_strategy}")
        if self.forecast_strategy == "direct_multi_horizon" and not isinstance(
            self.model, DirectMultiHorizonXGBModel
        ):
            raise ConfigurationError(
                "Strategy 'direct_multi_horizon' requires a DirectMultiHorizonXGBModel artifact"
            )

    @classmethod
    def from_settings(cls, settings: EngineSettings | None = None) -> ForecastingEngine:
        """Load ONLY the approved Module 08 frozen model, metadata, and feature schema."""
        cfg = settings or load_engine_settings()
        model_path = cfg.model.model_dir / cfg.model.final_model_filename
        selection_path = cfg.model.model_dir / cfg.model.frozen_selection_filename
        schema_path = cfg.model.feature_schema_json
        feat_cfg_path = cfg.model.feature_config_yaml

        for path, label in (
            (model_path, "approved Module 08 model artifact"),
            (selection_path, "Module 08 frozen selection metadata"),
            (schema_path, "feature schema JSON"),
            (feat_cfg_path, "feature config YAML"),
        ):
            if not path.exists() or not path.is_file():
                raise FileNotFoundError(f"Required {label} not found: {path}")

        if model_path.is_symlink():
            raise ConfigurationError(
                f"Refusing to deserialize symlinked model artifact: {model_path}"
            )
        try:
            model_path.resolve().relative_to(cfg.model.model_dir.resolve())
        except ValueError as exc:
            raise ConfigurationError(
                f"Model artifact path escapes configured model_dir: {model_path}"
            ) from exc

        frozen_selection = json.loads(selection_path.read_text(encoding="utf-8"))
        for req_key in ("selected_trial_id", "selected_model_family", "forecast_mode"):
            if req_key not in frozen_selection:
                raise ConfigurationError(
                    f"Frozen selection metadata missing required field {req_key!r}"
                )

        expected_sha = frozen_selection.get("model_artifact_sha256")
        if expected_sha is not None:
            verify_sha256(model_path, str(expected_sha))
        elif cfg.model.require_verified_checksum:
            raise ConfigurationError(
                "Frozen selection metadata missing 'model_artifact_sha256' checksum; "
                "refusing untrusted model deserialization"
            )

        model = joblib.load(model_path)
        if not (
            isinstance(model, DirectMultiHorizonXGBModel)
            or (hasattr(model, "predict") and callable(model.predict))
        ):
            raise ConfigurationError(
                f"Deserialized artifact has unexpected type {type(model).__name__}"
            )
        feature_schema = FeatureSchema.model_validate_json(schema_path.read_text(encoding="utf-8"))
        feature_settings = load_feature_settings(feat_cfg_path)

        return cls(
            settings=cfg,
            model=model,
            frozen_selection=frozen_selection,
            feature_schema=feature_schema,
            feature_settings=feature_settings,
        )

    @classmethod
    def from_config(cls, config_path: str | Path | None = None) -> ForecastingEngine:
        """Instantiate engine from YAML config path (defaults to configs/engine.yaml)."""
        return cls.from_settings(load_engine_settings(config_path))

    def _apply_prediction_guardrail(self, raw_value: float, step_ts: pd.Timestamp) -> float:
        if not np.isfinite(raw_value):
            raise DataValidationError(
                f"Model produced non-finite prediction ({raw_value}) at {step_ts}"
            )
        min_kw = self.settings.forecasting.min_valid_kw
        max_kw = self.settings.forecasting.max_valid_kw
        policy = self.settings.forecasting.out_of_bounds_policy

        if raw_value < min_kw:
            if policy == "clip_lower_zero":
                self._logger.warning(
                    "prediction_clipped_to_lower_bound",
                    extra={"timestamp": str(step_ts), "raw_kw": raw_value, "clipped_kw": min_kw},
                )
                return float(min_kw)
            raise DataValidationError(
                f"Model produced physically invalid prediction ({raw_value:.4f} kW < {min_kw}) "
                f"at {step_ts}"
            )
        if raw_value > max_kw:
            raise DataValidationError(
                f"Model produced prediction exceeding max physical bound "
                f"({raw_value:.4f} kW > {max_kw}) at {step_ts}"
            )
        return float(raw_value)

    def _prepare_history_buffers(
        self,
        history_df: pd.DataFrame,
        origin_ts: pd.Timestamp,
    ) -> tuple[
        np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, pd.Timestamp, pd.Timestamp, int
    ]:
        ts_col = self.feature_settings.dataset.timestamp_column
        target_col = self.feature_settings.dataset.target_column
        max_lookback = self.feature_schema.max_lookback_hours
        include_q = self.feature_settings.features.include_quality_lags

        if history_df.empty:
            raise DataValidationError("Historical readings DataFrame is empty")
        if ts_col not in history_df.columns or target_col not in history_df.columns:
            raise DataValidationError(f"History must contain columns {ts_col!r} and {target_col!r}")

        work = history_df.copy()
        try:
            work[ts_col] = pd.to_datetime(work[ts_col], errors="raise")
        except (TypeError, ValueError) as exc:
            raise DataValidationError(f"Invalid timestamp in historical readings: {exc}") from exc

        if work[ts_col].isna().any():
            raise DataValidationError("Historical readings contain NaT timestamps")
        if work[ts_col].duplicated().any():
            raise DataValidationError("Historical readings contain duplicate timestamps")

        if work[ts_col].dt.tz is not None:
            work[ts_col] = work[ts_col].dt.tz_convert("UTC").dt.tz_localize(None)
        if origin_ts.tzinfo is not None:
            origin_ts = origin_ts.tz_convert("UTC").tz_localize(None)

        # Filter strictly < forecast_origin so future actuals can NEVER leak into features
        work = work[work[ts_col] < origin_ts].sort_values(ts_col, kind="mergesort")
        work = work.reset_index(drop=True)
        if len(work) < max_lookback:
            raise DataValidationError(
                f"Insufficient historical readings strictly before {origin_ts}: "
                f"found {len(work)} hours, require at least {max_lookback} consecutive hours"
            )

        required_start = origin_ts - pd.Timedelta(hours=max_lookback)
        required_end = origin_ts - pd.Timedelta(hours=1)
        expected_grid = pd.date_range(required_start, required_end, freq="1h")

        window = work[work[ts_col] >= required_start].reset_index(drop=True)
        if len(window) != max_lookback or not window[ts_col].equals(pd.Series(expected_grid)):
            raise DataValidationError(
                f"Missing or misaligned hourly timestamps in required lookback window "
                f"[{required_start} .. {required_end}] before forecast origin {origin_ts}"
            )

        target_vals = window[target_col].to_numpy(dtype=np.float64)
        if not np.isfinite(target_vals).all() or (target_vals < 0.0).any():
            raise DataValidationError(
                "Historical target load contains NaN, infinite, or negative values"
            )

        if include_q:
            q_cols = (
                "is_complete_hour",
                "completeness_ratio",
                "imputed_cell_count",
                "dst_adjusted_intervals",
            )
            for col in q_cols:
                if col not in window.columns:
                    raise DataValidationError(f"Missing required quality column {col!r}")
            tail_q = window.iloc[-24:]
            q_comp = tail_q["is_complete_hour"].astype(np.float64).to_numpy()
            q_ratio = tail_q["completeness_ratio"].astype(np.float64).to_numpy()
            q_imp = tail_q["imputed_cell_count"].astype(np.float64).to_numpy()
            q_dst = tail_q["dst_adjusted_intervals"].astype(np.float64).to_numpy()
        else:
            q_comp = np.ones(24, dtype=np.float64)
            q_ratio = np.ones(24, dtype=np.float64)
            q_imp = np.zeros(24, dtype=np.float64)
            q_dst = np.zeros(24, dtype=np.float64)

        return (
            target_vals,
            q_comp,
            q_ratio,
            q_imp,
            q_dst,
            pd.Timestamp(window[ts_col].iloc[0]),
            pd.Timestamp(window[ts_col].iloc[-1]),
            int(len(window)),
        )

    def _run_24h_inference(
        self,
        *,
        target_hist: np.ndarray,
        q_comp: np.ndarray,
        q_ratio: np.ndarray,
        q_imp: np.ndarray,
        q_dst: np.ndarray,
        origin_ts: pd.Timestamp,
    ) -> list[ForecastPoint]:
        horizon = self.settings.forecasting.horizon_hours
        max_lookback = self.feature_schema.max_lookback_hours
        lags = sorted(self.feature_settings.features.lag_hours)
        rolling_wins = sorted(self.feature_settings.features.rolling_windows_hours)
        include_cyc = self.feature_settings.features.include_cyclical
        include_q = self.feature_settings.features.include_quality_lags

        buf = np.full((1, max_lookback + horizon), np.nan, dtype=np.float64)
        buf[0, :max_lookback] = target_hist

        q_comp_buf = np.ones((1, 24 + horizon), dtype=np.float64)
        q_ratio_buf = np.ones((1, 24 + horizon), dtype=np.float64)
        q_imp_buf = np.zeros((1, 24 + horizon), dtype=np.float64)
        q_dst_buf = np.zeros((1, 24 + horizon), dtype=np.float64)
        q_comp_buf[0, :24] = q_comp
        q_ratio_buf[0, :24] = q_ratio
        q_imp_buf[0, :24] = q_imp
        q_dst_buf[0, :24] = q_dst

        points: list[ForecastPoint] = []
        for k in range(horizon):
            step_ts = origin_ts + pd.Timedelta(hours=k)
            step_idx = pd.DatetimeIndex([step_ts])
            feat_dict: dict[str, np.ndarray] = _calendar_arrays(
                step_idx, include_cyclical=include_cyc
            )

            # Recursive / seasonal_naive shift cursor cur_pos = max_lookback + k;
            # Direct multi-horizon strictly anchors lag/rolling cursor at max_lookback.
            cursor = (
                max_lookback
                if self.forecast_strategy == "direct_multi_horizon"
                else (max_lookback + k)
            )
            q_cursor = 24 if self.forecast_strategy == "direct_multi_horizon" else (24 + k)

            for lag in lags:
                feat_dict[f"lag_{lag}h"] = buf[:, cursor - lag]

            for win in rolling_wins:
                w_slice = buf[:, cursor - win : cursor]
                feat_dict[f"rolling_mean_{win}h"] = np.mean(w_slice, axis=1)
                feat_dict[f"rolling_std_{win}h"] = np.std(w_slice, axis=1, ddof=1)
                feat_dict[f"rolling_min_{win}h"] = np.min(w_slice, axis=1)
                feat_dict[f"rolling_max_{win}h"] = np.max(w_slice, axis=1)

            if include_q:
                feat_dict["lag_1h_is_complete_hour"] = q_comp_buf[:, q_cursor - 1].astype(np.int32)
                feat_dict["lag_1h_completeness_ratio"] = q_ratio_buf[:, q_cursor - 1]
                feat_dict["lag_1h_imputed_cell_count"] = q_imp_buf[:, q_cursor - 1].astype(np.int32)
                feat_dict["lag_1h_dst_adjusted_intervals"] = q_dst_buf[:, q_cursor - 1].astype(
                    np.int32
                )
                feat_dict["rolling_24h_imputed_cells"] = np.sum(
                    q_imp_buf[:, q_cursor - 24 : q_cursor], axis=1
                )
                feat_dict["rolling_24h_complete_hours"] = np.sum(
                    q_comp_buf[:, q_cursor - 24 : q_cursor], axis=1
                )

            x_step = pd.DataFrame(feat_dict)[self.feature_schema.feature_names]
            if isinstance(self.model, DirectMultiHorizonXGBModel):
                raw_pred = float(self.model.predict_horizon_step(x_step, k)[0])
            else:
                raw_pred = float(self.model.predict(x_step)[0])

            pred_kw = self._apply_prediction_guardrail(raw_pred, step_ts)
            if self.forecast_strategy != "direct_multi_horizon":
                buf[0, max_lookback + k] = pred_kw

            points.append(
                ForecastPoint(
                    horizon_step=k + 1,
                    timestamp_start=step_ts.to_pydatetime(),
                    predicted_kw=pred_kw,
                    predicted_kwh=pred_kw * 1.0,
                    lower_bound_kw=None,
                    upper_bound_kw=None,
                )
            )
        return points

    def predict_from_dataframe(
        self,
        history_df: pd.DataFrame,
        *,
        forecast_origin: datetime | pd.Timestamp | str,
        dataset_id: str | None = None,
        execution_mode: Literal["historical_replay", "scheduled_forecast"] = "historical_replay",
    ) -> ForecastResponse:
        """Generate a validated, traceable 24-hour forecast starting at forecast_origin."""
        origin_ts = pd.Timestamp(forecast_origin)
        if pd.isna(origin_ts):
            raise DataValidationError(f"Invalid forecast_origin timestamp: {forecast_origin}")

        ds_id = dataset_id or self.settings.data.dataset_id
        (
            target_hist,
            q_comp,
            q_ratio,
            q_imp,
            q_dst,
            hist_start,
            hist_end,
            hist_rows_used,
        ) = self._prepare_history_buffers(history_df, origin_ts)

        points = self._run_24h_inference(
            target_hist=target_hist,
            q_comp=q_comp,
            q_ratio=q_ratio,
            q_imp=q_imp,
            q_dst=q_dst,
            origin_ts=origin_ts,
        )

        pred_vals = np.array([p.predicted_kw for p in points], dtype=np.float64)
        total_kwh = float(sum(p.predicted_kwh for p in points))
        peak_kw = float(np.max(pred_vals))

        hist_digest = hashlib.sha256(target_hist.tobytes()).hexdigest()[:16]
        seed_key = (
            f"{ds_id}|{self.model_version}|{self.forecast_strategy}|"
            f"{origin_ts.isoformat()}|{execution_mode}|{hist_digest}"
        )
        run_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, seed_key))

        uncertainty_method = (
            "validated_conformal"
            if self.settings.forecasting.allow_uncertainty_intervals
            else "not_included_no_validated_intervals"
        )

        self._logger.info(
            "forecast_generated",
            extra={
                "run_id": run_id,
                "model_version": self.model_version,
                "forecast_strategy": self.forecast_strategy,
                "execution_mode": execution_mode,
                "forecast_origin": origin_ts.isoformat(),
                "summary_total_kwh": round(total_kwh, 3),
                "summary_peak_kw": round(peak_kw, 3),
            },
        )

        return ForecastResponse(
            run_id=run_id,
            dataset_id=ds_id,
            model_version=self.model_version,
            model_family=self.model_family,
            forecast_strategy=self.forecast_strategy,
            feature_version=self.feature_schema.feature_version,
            execution_mode=execution_mode,
            forecast_origin=origin_ts.to_pydatetime(),
            horizon_hours=self.settings.forecasting.horizon_hours,
            history_start=hist_start.to_pydatetime(),
            history_end=hist_end.to_pydatetime(),
            history_rows_used=hist_rows_used,
            uncertainty_method=uncertainty_method,
            summary_peak_kw=peak_kw,
            summary_total_kwh=total_kwh,
            predictions=points,
        )

    def predict(self, request: ForecastRequest) -> ForecastResponse:
        """Validate a Pydantic ForecastRequest and return a 24-hour ForecastResponse."""
        records = [pt.model_dump() for pt in request.historical_readings]
        history_df = pd.DataFrame.from_records(records)
        return self.predict_from_dataframe(
            history_df,
            forecast_origin=request.forecast_origin,
            dataset_id=request.dataset_id,
            execution_mode=request.execution_mode,
        )
