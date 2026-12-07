"""Peak detection, flexible-load simulation, MILP optimization, and evaluation package."""

from gridsmart.optimization.device_config import (
    DeviceSettings,
    DeviceTemplateConfig,
    ScenarioCountsConfig,
    SimulationGeneralConfig,
    load_device_settings,
)
from gridsmart.optimization.device_schemas import (
    DeviceDemandProfile,
    DeviceType,
    FlexibleDevice,
    FlexibleLoadScenario,
    ScenarioLevel,
    is_contiguous_active_run,
)
from gridsmart.optimization.device_simulator import (
    compute_device_profiles_and_totals,
    generate_simulated_devices,
)
from gridsmart.optimization.eval_config import (
    EvaluationDayConfig,
    EvaluationSettings,
    load_evaluation_settings,
)
from gridsmart.optimization.eval_visualizations import generate_evaluation_charts
from gridsmart.optimization.evaluation import (
    EvaluationExperimentResult,
    build_limited_flexibility_scenario,
    evaluate_forecast_and_realized_case,
    run_optimization_evaluation,
)
from gridsmart.optimization.greedy import solve_greedy_schedule
from gridsmart.optimization.milp_config import (
    OptimizationOutputsConfig,
    OptimizationPolicyConfig,
    OptimizationSettings,
    SolverConfig,
    load_optimization_settings,
)
from gridsmart.optimization.milp_optimizer import (
    optimize_peak_load,
    validate_optimized_schedule,
    verify_solver_available,
)
from gridsmart.optimization.milp_schemas import (
    DeviceScheduleComparison,
    OptimizationResult,
    OptimizationStatus,
    SolverDiagnostics,
)
from gridsmart.optimization.optimization_store import fetch_optimization_run, save_optimization_run
from gridsmart.optimization.peak_config import (
    CapacityReferenceConfig,
    PeakOutputsConfig,
    PeakRiskSettings,
    RiskThresholdsConfig,
    load_peak_risk_settings,
)
from gridsmart.optimization.peak_detection import analyze_forecast_peaks, classify_utilization
from gridsmart.optimization.peak_schemas import (
    CapacityExceedanceEvent,
    DemandWarning,
    HourlyRiskAssessment,
    PeakAnalysisResult,
    PeakPeriod,
)
from gridsmart.optimization.peak_store import fetch_peak_analysis, save_peak_analysis
from gridsmart.optimization.scenario_store import fetch_flexible_scenario, save_flexible_scenario

__all__ = [
    "CapacityExceedanceEvent",
    "CapacityReferenceConfig",
    "DemandWarning",
    "DeviceDemandProfile",
    "DeviceScheduleComparison",
    "DeviceSettings",
    "DeviceTemplateConfig",
    "DeviceType",
    "EvaluationDayConfig",
    "EvaluationExperimentResult",
    "EvaluationSettings",
    "FlexibleDevice",
    "FlexibleLoadScenario",
    "HourlyRiskAssessment",
    "OptimizationOutputsConfig",
    "OptimizationPolicyConfig",
    "OptimizationResult",
    "OptimizationSettings",
    "OptimizationStatus",
    "PeakAnalysisResult",
    "PeakOutputsConfig",
    "PeakPeriod",
    "PeakRiskSettings",
    "RiskThresholdsConfig",
    "ScenarioCountsConfig",
    "ScenarioLevel",
    "SimulationGeneralConfig",
    "SolverConfig",
    "SolverDiagnostics",
    "analyze_forecast_peaks",
    "build_limited_flexibility_scenario",
    "classify_utilization",
    "compute_device_profiles_and_totals",
    "evaluate_forecast_and_realized_case",
    "fetch_flexible_scenario",
    "fetch_optimization_run",
    "fetch_peak_analysis",
    "generate_evaluation_charts",
    "generate_simulated_devices",
    "is_contiguous_active_run",
    "load_device_settings",
    "load_evaluation_settings",
    "load_optimization_settings",
    "load_peak_risk_settings",
    "optimize_peak_load",
    "run_optimization_evaluation",
    "save_flexible_scenario",
    "save_optimization_run",
    "save_peak_analysis",
    "solve_greedy_schedule",
    "validate_optimized_schedule",
    "verify_solver_available",
]
