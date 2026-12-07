# GridSmart Data Contracts & Compatibility Matrix

**Contract Version:** `1.0.0` (`src/gridsmart/pipeline/contracts.py`)

This document specifies the shared Pydantic data models, physical unit invariants, database foreign-key lineage, and cross-module compatibility checks enforced across the GridSmart pipeline.

---

## 1. Core Lineage & Identifier Chain

Every end-to-end GridSmart execution preserves full referential provenance:

```text
DatasetRecord (dataset_id)
  ├── HourlyEnergyReading (dataset_id, timestamp_start)
  ├── ApiDeviceRecord (device_id, dataset_id)
  └── ForecastRunRecord (run_id, dataset_id, model_version, feature_version, forecast_origin)
        ├── ForecastPointRecord (run_id, horizon_step 1..24, target_timestamp, predicted_kw, predicted_kwh)
        ├── PeakAnalysisRecord (analysis_id, run_id, dataset_id, model_version)
        └── SimulationScenarioRecord (scenario_id, run_id, dataset_id, scenario_level)
              ├── SimulatedDeviceRecord (scenario_id, device_id)
              └── OptimizationRunRecord (optimization_id, scenario_id, run_id, dataset_id, solver_name, status)
```

---

## 2. Shared Cross-Module Contracts

### 2.1 Feature Engineering <-> Model Serving (`validate_feature_model_compatibility`)
- **Feature Artifact:** `reports/features/feature_schema.json` (`FeatureSchema`)
- **Model Metadata:** `models/module_08/frozen_selection.json` and `models/module_08/model_card.json`
- **Enforced Rules:**
  - `FeatureSchema.schema_version` must match major version `1.x`.
  - `FeatureSchema.target_unit` must equal `"kW"`.
  - When a dataset ID is explicitly requested, `feature_schema.dataset_id == expected_dataset_id`.
  - `frozen_selection["selected_trial_id"]` must be present and match `model_card["frozen_selection"]["selected_trial_id"]` (and any `expected_model_version` pin).
  - `frozen_selection["held_out_test_used_for_selection"]` must strictly be `False`.

### 2.2 Forecasting <-> Flexible Load Scenario (`validate_scenario_compatibility`)
- **Forecast Model:** `ForecastResponse` (`horizon_hours = 24`, sorted `horizon_step` `1..24`)
- **Scenario Model:** `FlexibleLoadScenario` (`scenario_level` in `{"low", "medium", "high"}`)
- **Enforced Rules:**
  - Identical `dataset_id`, `model_version`, `forecast_origin`, and `horizon_hours == 24`.
  - Exact element-wise equality between the 24 forecast timestamps and `scenario.timestamps`.
  - Background demand arrays (`predicted_kw` vs `background_demand_kw`) must match within `atol = 1e-4` kW when `require_same_forecast_run=True`.
  - Cross-scenario comparison (`compare_optimization_scenarios`) is explicitly blocked with `DataValidationError` unless both runs share identical `dataset_id`, `run_id`, and `forecast_origin`.

### 2.3 Scenario <-> MILP Optimization (`validate_optimization_traceability`)
- **Optimization Model:** `OptimizationResult` (PuLP + HiGHS)
- **Enforced Rules:**
  - Strict ID chain: `optimization.dataset_id == scenario.dataset_id == forecast.dataset_id`, `optimization.run_id == scenario.run_id == forecast.run_id`, and `optimization.scenario_id == scenario.scenario_id`.
  - Consistent 1-hour step units (`kW` demand == `kWh` energy per hour interval).
  - Independent post-solve validation (`OptimizationResult.diagnostics.validation_passed`) verifies device power bounds, allowed windows, deadlines, continuity blocks, disabled devices remaining off, hard grid limits, and 100% energy conservation (`flexible_energy_preserved == True`) for every feasible solution.
  - Infeasible problems set `status = "infeasible"`, `is_valid_schedule = False`, and readable diagnostic text without returning partial/corrupted schedules.

### 2.4 Pipeline Execution Ledger (`PipelineExecutionReport`)
- Tracks every stage (`PipelineStepResult`: `step_name`, `status` in `{"completed", "failed", "skipped"}`, `attempts`, `duration_seconds`, `error_type`, `error_message`).
- Pydantic `@model_validator` rejects any `PipelineExecutionReport` where `overall_status == "completed"` if any step failed or was skipped, preventing partially failed executions from appearing successful.
