"""Feature engineering package for GridSmart."""

from gridsmart.features.builder import (
    FeatureBuildStats,
    build_feature_dataframe,
    build_inference_feature_row,
    fit_training_statistics,
    split_chronological,
    validate_feature_frame,
)
from gridsmart.features.config import FeatureSettings, load_feature_settings
from gridsmart.features.pipeline import FeaturePipelineResult, run_feature_pipeline
from gridsmart.features.schema import FeatureSchema, FeatureSpec, SplitBoundaryInfo

__all__ = [
    "FeatureBuildStats",
    "FeaturePipelineResult",
    "FeatureSchema",
    "FeatureSettings",
    "FeatureSpec",
    "SplitBoundaryInfo",
    "build_feature_dataframe",
    "build_inference_feature_row",
    "fit_training_statistics",
    "load_feature_settings",
    "run_feature_pipeline",
    "split_chronological",
    "validate_feature_frame",
]
