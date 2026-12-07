"""Forecasting model implementations and registry for Module 07."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

from gridsmart.exceptions import DataValidationError
from gridsmart.forecasting.config import ForecastingSettings


class ForecastModel(Protocol):
    """Common fit/predict interface shared across baselines and ML regressors."""

    model_name: str

    def fit(self, features: pd.DataFrame, target: pd.Series) -> ForecastModel:
        """Fit model using training features and target."""

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        """Generate predictions for feature rows."""


@dataclass
class SeasonalNaiveModel:
    """Seasonal naive baseline predicting target equal to lag_{lag_hours}h."""

    lag_hours: int
    model_name: str

    def fit(self, features: pd.DataFrame, target: pd.Series) -> SeasonalNaiveModel:
        col = f"lag_{self.lag_hours}h"
        if col not in features.columns:
            raise DataValidationError(f"Seasonal naive requires feature column {col!r}")
        if len(target) == 0:
            raise DataValidationError("Training target is empty")
        return self

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        col = f"lag_{self.lag_hours}h"
        if col not in features.columns:
            raise DataValidationError(f"Seasonal naive requires feature column {col!r}")
        return features[col].to_numpy(dtype=np.float64)


@dataclass
class SklearnPipelineModel:
    """Wrapper ensuring consistent feature ordering for scikit-learn / XGBoost models."""

    model_name: str
    estimator: Any
    feature_names: list[str] | None = None

    def fit(self, features: pd.DataFrame, target: pd.Series) -> SklearnPipelineModel:
        self.feature_names = list(features.columns)
        self.estimator.fit(features[self.feature_names], target.to_numpy(dtype=np.float64))
        return self

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        if self.feature_names is None:
            raise DataValidationError(f"Model {self.model_name} must be fitted before predict")
        return np.asarray(self.estimator.predict(features[self.feature_names]), dtype=np.float64)


def build_candidate_models(settings: ForecastingSettings) -> list[ForecastModel]:
    """Instantiate the 5 approved baseline and ML forecasting models."""
    seed = settings.evaluation.random_seed
    rf_cfg = settings.models.random_forest
    xgb_cfg = settings.models.xgboost

    return [
        SeasonalNaiveModel(lag_hours=24, model_name="seasonal_naive_24h"),
        SeasonalNaiveModel(lag_hours=168, model_name="seasonal_naive_168h"),
        SklearnPipelineModel(
            model_name="linear_regression",
            estimator=Pipeline(
                steps=[
                    ("scaler", StandardScaler()),
                    ("regressor", LinearRegression()),
                ]
            ),
        ),
        SklearnPipelineModel(
            model_name="random_forest",
            estimator=RandomForestRegressor(
                n_estimators=rf_cfg.n_estimators,
                max_depth=rf_cfg.max_depth,
                min_samples_leaf=rf_cfg.min_samples_leaf,
                random_state=seed,
                n_jobs=rf_cfg.n_jobs,
            ),
        ),
        SklearnPipelineModel(
            model_name="xgboost",
            estimator=XGBRegressor(
                n_estimators=xgb_cfg.n_estimators,
                learning_rate=xgb_cfg.learning_rate,
                max_depth=xgb_cfg.max_depth,
                subsample=xgb_cfg.subsample,
                colsample_bytree=xgb_cfg.colsample_bytree,
                reg_lambda=xgb_cfg.reg_lambda,
                random_state=seed,
                n_jobs=xgb_cfg.n_jobs,
                tree_method="hist",
            ),
        ),
    ]
