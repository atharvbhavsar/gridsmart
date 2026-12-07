export type DeviceType =
  | "ev_charger"
  | "washing_machine"
  | "water_heater"
  | "water_pump";

export type ScenarioLevel = "low" | "medium" | "high";

export type FleetMode = "reference" | "community_fleets";

export type RiskLevel =
  | "normal"
  | "high"
  | "critical"
  | "overload"
  | "unknown_capacity";

export type OptimizationStatus =
  | "optimal"
  | "feasible"
  | "infeasible"
  | "unbounded"
  | "timeout"
  | "error";

export interface ErrorResponse {
  request_id: string;
  error_code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
}

export interface ReadyResponse {
  status: "ready" | "not_ready";
  checks: Record<string, string>;
}

export interface DatasetSummary {
  dataset_id: string;
  dataset_name: string;
  source_name: string;
  timezone: string;
  timestamp_convention: string;
  power_unit: string;
  energy_unit: string;
  resolution_minutes: number;
  customer_count: number;
  start_timestamp: string;
  end_timestamp: string;
  row_count: number;
  is_simulated_community: boolean;
}

export interface DatasetListResponse {
  total: number;
  limit: number;
  offset: number;
  items: DatasetSummary[];
}

export interface HistoryPoint {
  dataset_id: string;
  timestamp_start: string;
  avg_power_kw: number;
  energy_kwh: number;
  peak_15min_kw: number;
  min_15min_kw: number;
  completeness_ratio: number;
  is_complete_hour: boolean;
  is_simulated_aggregate: boolean;
}

export interface HistoryListResponse {
  dataset_id: string;
  total: number;
  limit: number;
  offset: number;
  items: HistoryPoint[];
}

export interface ForecastPoint {
  horizon_step: number;
  timestamp_start: string;
  predicted_kw: number;
  predicted_kwh: number;
  lower_bound_kw: number | null;
  upper_bound_kw: number | null;
}

export interface ForecastResponse {
  run_id: string;
  dataset_id: string;
  model_version: string;
  model_family: string;
  forecast_strategy: string;
  feature_version: string;
  execution_mode: "historical_replay" | "scheduled_forecast";
  forecast_origin: string;
  horizon_hours: number;
  history_start: string;
  history_end: string;
  history_rows_used: number;
  uncertainty_method: string;
  summary_peak_kw: number;
  summary_total_kwh: number;
  predictions: ForecastPoint[];
}

export interface CreateForecastRequest {
  forecast_origin: string;
  dataset_id?: string;
  execution_mode: "historical_replay" | "scheduled_forecast";
  force_recompute?: boolean;
}

export interface HourlyRiskAssessment {
  horizon_step: number;
  timestamp_start: string;
  predicted_kw: number;
  is_peak_hour: boolean;
  utilization_pct: number | null;
  risk_level: RiskLevel;
  is_capacity_exceedance: boolean;
}

export interface PeakPeriod {
  period_id: number;
  start_timestamp: string;
  last_hour_start: string;
  duration_hours: number;
  horizon_steps: number[];
  peak_kw: number;
  peak_timestamp: string;
  mean_kw: number;
  max_utilization_pct: number;
  highest_risk_level: "high" | "critical" | "overload";
}

export interface CapacityExceedanceEvent {
  event_id: number;
  start_timestamp: string;
  last_hour_start: string;
  duration_hours: number;
  horizon_steps: number[];
  max_predicted_kw: number;
  max_excess_kw: number;
  max_utilization_pct: number;
  total_excess_kwh: number;
}

export interface DemandWarning {
  code: string;
  severity: "info" | "warning" | "high" | "critical";
  is_simulated: boolean;
  affected_hours: number[];
  affected_timestamps: string[];
  threshold_pct: number | null;
  message: string;
}

export interface PeakAnalysisResult {
  analysis_id: string;
  run_id: string;
  dataset_id: string;
  model_version: string;
  forecast_strategy: string;
  execution_mode: string;
  forecast_origin: string;
  horizon_hours: number;
  peak_kw: number;
  peak_timestamps: string[];
  peak_horizon_steps: number[];
  min_kw: number;
  min_timestamps: string[];
  average_kw: number;
  total_kwh: number;
  load_factor: number | null;
  load_factor_status: string;
  configured_capacity_kw: number | null;
  capacity_known: boolean;
  is_simulated_capacity: boolean;
  capacity_label: string;
  capacity_disclaimer: string;
  overall_risk_level: RiskLevel;
  high_risk_hour_count: number;
  exceedance_hour_count: number;
  max_utilization_pct: number | null;
  max_excess_kw: number | null;
  hourly_assessments: HourlyRiskAssessment[];
  peak_periods: PeakPeriod[];
  exceedance_events: CapacityExceedanceEvent[];
  warnings: DemandWarning[];
}

export interface DeviceResponse {
  device_id: string;
  dataset_id: string;
  device_type: DeviceType;
  rated_power_kw: number;
  required_energy_kwh: number;
  required_duration_hours: number;
  earliest_step: number;
  deadline_step: number;
  allowed_intervals: number[];
  interruptible: boolean;
  is_overnight_window: boolean;
  original_schedule: number[];
  enabled: boolean;
  is_simulated: boolean;
  created_at_utc: string;
  updated_at_utc: string;
}

export interface DeviceListResponse {
  total: number;
  limit: number;
  offset: number;
  items: DeviceResponse[];
}

export interface DeviceCreateRequest {
  device_id: string;
  dataset_id?: string;
  device_type: DeviceType;
  rated_power_kw: number;
  required_duration_hours: number;
  allowed_intervals: number[];
  interruptible: boolean;
  is_overnight_window: boolean;
  original_schedule: number[];
  enabled: boolean;
}

export interface DeviceUpdateRequest {
  device_type?: DeviceType;
  rated_power_kw?: number;
  required_duration_hours?: number;
  allowed_intervals?: number[];
  interruptible?: boolean;
  is_overnight_window?: boolean;
  original_schedule?: number[];
  enabled?: boolean;
}

export interface CreateOptimizationRunRequest {
  forecast_run_id: string;
  scenario_level: ScenarioLevel;
  use_registered_devices: boolean;
  fleet_mode?: FleetMode;
  target_flex_share_pct?: number | null;
  hard_capacity_kw?: number | null;
  seed?: number | null;
}

export interface SolverDiagnostics {
  solver_name: string;
  status: OptimizationStatus;
  raw_lp_status: number;
  raw_lp_status_label: string;
  raw_solution_status: number;
  raw_solution_status_label: string;
  solve_time_seconds: number;
  secondary_solve_time_seconds: number;
  secondary_applied: boolean;
  binary_variable_count: number;
  constraint_count: number;
  time_limit_seconds: number;
  hard_capacity_kw: number | null;
  validation_passed: boolean;
  message: string;
}

export interface DeviceScheduleComparison {
  device_id: string;
  device_type: DeviceType;
  enabled: boolean;
  interruptible: boolean;
  rated_power_kw: number;
  required_energy_kwh: number;
  original_schedule: number[];
  optimized_schedule: number[];
  original_start_step: number | null;
  optimized_start_step: number | null;
  start_shift_hours: number;
  delivered_energy_kwh: number;
}

export interface DeviceDemandProfile {
  device_id: string;
  device_type: DeviceType;
  enabled: boolean;
  hourly_kw: number[];
  total_kwh: number;
}

export interface OptimizationResult {
  optimization_id: string;
  scenario_id: string;
  run_id: string;
  dataset_id: string;
  scenario_level: string;
  forecast_origin: string;
  horizon_hours: number;
  timestamps: string[];
  status: OptimizationStatus;
  is_valid_schedule: boolean;
  diagnostics: SolverDiagnostics;
  formulation_assumptions: string;
  background_demand_kw: number[];
  original_flexible_kw: number[];
  original_total_kw: number[];
  optimized_flexible_kw: number[];
  optimized_total_kw: number[];
  original_peak_kw: number;
  optimized_peak_kw: number | null;
  peak_reduction_kw: number | null;
  peak_reduction_pct: number | null;
  background_total_kwh: number;
  original_total_kwh: number;
  optimized_total_kwh: number | null;
  flexible_energy_preserved: boolean;
  device_comparisons: DeviceScheduleComparison[];
  optimized_device_profiles: DeviceDemandProfile[];
}

export interface TrainingRoundPoint {
  round: number;
  train_rmse_kw: number;
  val_rmse_kw: number;
}

export interface TrainingHistorySummary {
  model_version: string;
  total_rounds: number;
  final_train_rmse_kw: number;
  final_val_rmse_kw: number;
  best_val_round: number;
  best_val_rmse_kw: number;
  history: TrainingRoundPoint[];
}

export interface ForecastingMetricsResponse {
  selected_model: Record<string, unknown>;
  validation_models: Record<string, unknown>[];
  held_out_test_comparison: Record<string, unknown>[];
  dataset_splits?: Record<string, unknown>;
  training_metadata?: Record<string, unknown>;
  training_history?: TrainingHistorySummary | Record<string, unknown>;
  error_analysis?: {
    hourly?: Record<string, unknown>[];
    horizon?: Record<string, unknown>[];
    daytype?: Record<string, unknown>[];
    seasonal?: Record<string, unknown>[];
  };
}

export interface TestPredictionPoint {
  timestamp_start: string;
  actual_kw: number;
  predicted_kw: number;
  residual_kw: number;
  abs_error_kw: number;
}

export interface DailyPredictionError {
  date: string;
  mae_kw: number;
  wape_pct: number;
  peak_magnitude_error_kw: number;
  peak_timing_error_hours: number;
}

export interface ResidualBin {
  bin_label: string;
  bin_center_kw: number;
  count: number;
}

export interface TestPredictionsResponse {
  model_name: string;
  total_points: number;
  window: "1d" | "7d" | "30d" | "all";
  points: TestPredictionPoint[];
  daily_errors: DailyPredictionError[];
  residual_histogram: ResidualBin[];
}

export interface OptimizationMetricsResponse {
  total_db_optimization_runs: number;
  summary_by_method_and_level: Record<string, unknown>[];
  summary_by_day: Record<string, unknown>[];
}

export interface ReportContentResponse {
  report_id: string;
  title: string;
  content_type: "application/json" | "text/markdown";
  content: unknown;
}
