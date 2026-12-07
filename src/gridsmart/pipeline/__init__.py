"""Module 16 end-to-end orchestration, shared data contracts, and version compatibility guards."""

from gridsmart.pipeline.contracts import (
    CONTRACT_VERSION,
    PipelineExecutionReport,
    PipelineStepResult,
    RetryPolicy,
    compare_optimization_scenarios,
    execute_with_retry,
    validate_feature_model_compatibility,
    validate_optimization_traceability,
    validate_scenario_compatibility,
)
from gridsmart.pipeline.orchestrator import (
    OfflinePipelineConfig,
    OnlineReplayConfig,
    run_offline_pipeline,
    run_online_workflow,
)

__all__ = [
    "CONTRACT_VERSION",
    "OfflinePipelineConfig",
    "OnlineReplayConfig",
    "PipelineExecutionReport",
    "PipelineStepResult",
    "RetryPolicy",
    "compare_optimization_scenarios",
    "execute_with_retry",
    "run_offline_pipeline",
    "run_online_workflow",
    "validate_feature_model_compatibility",
    "validate_optimization_traceability",
    "validate_scenario_compatibility",
]
