import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "./App";
import { ApiClientError, GridSmartApiClient } from "./api/client";
import type {
  CreateForecastRequest,
  CreateOptimizationRunRequest,
  DatasetListResponse,
  DeviceCreateRequest,
  DeviceListResponse,
  DeviceResponse,
  DeviceUpdateRequest,
  ForecastResponse,
  ForecastingMetricsResponse,
  HealthResponse,
  HistoryListResponse,
  OptimizationMetricsResponse,
  OptimizationResult,
  PeakAnalysisResult,
  ReadyResponse,
  ReportContentResponse,
  TestPredictionsResponse,
} from "./types/api";

function make24Timestamps(originIso: string): string[] {
  const base = Date.parse(originIso.endsWith("Z") ? originIso : `${originIso}Z`);
  return Array.from({ length: 24 }, (_, idx) =>
    new Date(base + idx * 3600 * 1000).toISOString().slice(0, 19)
  );
}

class MockGridSmartClient extends GridSmartApiClient {
  public failForecast = false;
  public forceInfeasible = false;
  public lastOptRequest: CreateOptimizationRunRequest | null = null;

  private devices: DeviceResponse[] = [
    {
      device_id: "sim_pump_001",
      dataset_id: "uci_community_311_v1",
      device_type: "water_pump",
      rated_power_kw: 12000,
      required_duration_hours: 2,
      required_energy_kwh: 24000,
      earliest_step: 0,
      deadline_step: 24,
      allowed_intervals: Array.from({ length: 24 }, (_, i) => i),
      interruptible: true,
      is_overnight_window: false,
      original_schedule: Array.from({ length: 24 }, (_, h) => (h === 18 || h === 19 ? 1 : 0)),
      enabled: true,
      is_simulated: true,
      created_at_utc: "2026-04-01T00:00:00Z",
      updated_at_utc: "2026-04-01T00:00:00Z",
    },
  ];

  private forecastsById = new Map<string, ForecastResponse>();

  constructor() {
    super("http://mock.local");
  }

  public override async getHealth(): Promise<HealthResponse> {
    return { status: "ok", service: "GridSmart API", version: "1.0.0" };
  }

  public override async getReady(): Promise<ReadyResponse> {
    return {
      status: "ready",
      checks: { database: "ok", model_artifact: "ok" },
    };
  }

  public override async getDatasets(): Promise<DatasetListResponse> {
    return {
      total: 1,
      limit: 20,
      offset: 0,
      items: [
        {
          dataset_id: "uci_community_311_v1",
          dataset_name: "UCI 311-Customer Community Demand",
          source_name: "UCI",
          timezone: "UTC",
          timestamp_convention: "hour_start",
          power_unit: "kW",
          energy_unit: "kWh",
          resolution_minutes: 60,
          customer_count: 311,
          start_timestamp: "2012-01-01T00:00:00",
          end_timestamp: "2014-12-31T23:00:00",
          row_count: 26304,
          is_simulated_community: false,
        },
      ],
    };
  }

  public override async getHistory(params?: {
    start_timestamp?: string;
  }): Promise<HistoryListResponse> {
    const ts = make24Timestamps(params?.start_timestamp ?? "2014-07-23T00:00:00");
    return {
      dataset_id: "uci_community_311_v1",
      total: ts.length,
      limit: 200,
      offset: 0,
      items: ts.map((t, i) => ({
        dataset_id: "uci_community_311_v1",
        timestamp_start: t,
        avg_power_kw: 220000 + i * 3500,
        energy_kwh: 220000 + i * 3500,
        peak_15min_kw: 225000 + i * 3500,
        min_15min_kw: 215000 + i * 3500,
        completeness_ratio: 1,
        is_complete_hour: true,
        is_simulated_aggregate: false,
      })),
    };
  }

  public override async createForecast(req: CreateForecastRequest): Promise<ForecastResponse> {
    if (this.failForecast) {
      throw new ApiClientError(500, "FORECAST_ERROR", "Synthetic forecast failure");
    }
    const ts = make24Timestamps(req.forecast_origin);
    const predictions = ts.map((t, idx) => {
      const kw = 240000 + (idx === 18 ? 128000 : idx * 2500);
      return {
        horizon_step: idx + 1,
        timestamp_start: t,
        predicted_kw: kw,
        predicted_kwh: kw,
        lower_bound_kw: kw - 8000,
        upper_bound_kw: kw + 8000,
      };
    });
    const fc: ForecastResponse = {
      run_id: `fc-${req.forecast_origin.slice(0, 10)}`,
      dataset_id: req.dataset_id ?? "uci_community_311_v1",
      model_version: "xgb_lr05_d4_n400_sub85_l1",
      model_family: "XGBoostRegressor",
      forecast_strategy: "recursive_24h",
      feature_version: "v1",
      execution_mode: req.execution_mode,
      forecast_origin: req.forecast_origin,
      horizon_hours: 24,
      history_start: "2014-07-10T00:00:00",
      history_end: "2014-07-23T23:00:00",
      history_rows_used: 336,
      uncertainty_method: "empirical_residual",
      summary_peak_kw: 368000,
      summary_total_kwh: predictions.reduce((acc, p) => acc + p.predicted_kwh, 0),
      predictions,
    };
    this.forecastsById.set(fc.run_id, fc);
    return fc;
  }

  public override async getForecastPeaks(runId: string): Promise<PeakAnalysisResult> {
    const fc = this.forecastsById.get(runId);
    const preds = fc?.predictions ?? [];
    return {
      analysis_id: `pk-${runId}`,
      run_id: runId,
      dataset_id: "uci_community_311_v1",
      model_version: "xgb_lr05_d4_n400_sub85_l1",
      forecast_strategy: "recursive_24h",
      execution_mode: "historical_replay",
      forecast_origin: fc?.forecast_origin ?? "2014-07-24T00:00:00Z",
      horizon_hours: 24,
      peak_kw: 368000,
      peak_timestamps: [preds[18]?.timestamp_start ?? "2014-07-24T18:00:00"],
      peak_horizon_steps: [19],
      min_kw: 240000,
      min_timestamps: ["2014-07-24T00:00:00"],
      average_kw: 270000,
      total_kwh: 6480000,
      load_factor: 0.7337,
      load_factor_status: "good",
      configured_capacity_kw: 350000,
      capacity_known: true,
      is_simulated_capacity: true,
      capacity_label: "Simulated Peak Threshold (350 MW)",
      capacity_disclaimer: "Simulated threshold for demonstration.",
      overall_risk_level: "critical",
      high_risk_hour_count: 2,
      exceedance_hour_count: 1,
      max_utilization_pct: 105.1,
      max_excess_kw: 18000,
      hourly_assessments: preds.map((p) => ({
        horizon_step: p.horizon_step,
        timestamp_start: p.timestamp_start,
        predicted_kw: p.predicted_kw,
        is_peak_hour: p.horizon_step === 19,
        utilization_pct: (p.predicted_kw / 350000) * 100,
        risk_level: p.predicted_kw > 350000 ? "overload" : "normal",
        is_capacity_exceedance: p.predicted_kw > 350000,
      })),
      peak_periods: [],
      exceedance_events: [],
      warnings: [],
    };
  }

  public override async listDevices(): Promise<DeviceListResponse> {
    return {
      total: this.devices.length,
      limit: 100,
      offset: 0,
      items: [...this.devices],
    };
  }

  public override async createDevice(req: DeviceCreateRequest): Promise<DeviceResponse> {
    const created: DeviceResponse = {
      ...req,
      dataset_id: req.dataset_id ?? "uci_community_311_v1",
      required_energy_kwh: req.rated_power_kw * req.required_duration_hours,
      earliest_step: Math.min(...req.allowed_intervals),
      deadline_step: Math.max(...req.allowed_intervals) + 1,
      is_simulated: true,
      created_at_utc: "2026-04-01T00:00:00Z",
      updated_at_utc: "2026-04-01T00:00:00Z",
    };
    this.devices.push(created);
    return created;
  }

  public override async updateDevice(
    deviceId: string,
    req: DeviceUpdateRequest
  ): Promise<DeviceResponse> {
    const existing = this.devices.find((d) => d.device_id === deviceId);
    if (!existing) {
      throw new ApiClientError(404, "NOT_FOUND", "Device not found");
    }
    Object.assign(existing, req);
    return existing;
  }

  public override async deleteDevice(deviceId: string): Promise<void> {
    this.devices = this.devices.filter((d) => d.device_id !== deviceId);
  }

  public override async createOptimizationRun(
    req: CreateOptimizationRunRequest
  ): Promise<OptimizationResult> {
    this.lastOptRequest = req;
    const ts = make24Timestamps("2014-07-24T00:00:00");
    if (this.forceInfeasible) {
      return {
        optimization_id: "opt-inf-1",
        scenario_id: "scen-inf",
        run_id: req.forecast_run_id,
        dataset_id: "uci_community_311_v1",
        scenario_level: req.scenario_level,
        forecast_origin: "2014-07-24T00:00:00",
        horizon_hours: 24,
        timestamps: ts,
        status: "infeasible",
        is_valid_schedule: false,
        diagnostics: {
          solver_name: "HiGHS",
          status: "infeasible",
          raw_lp_status: -1,
          raw_lp_status_label: "Infeasible",
          raw_solution_status: 0,
          raw_solution_status_label: "NoSolution",
          solve_time_seconds: 0.01,
          secondary_solve_time_seconds: 0,
          secondary_applied: false,
          binary_variable_count: 48,
          constraint_count: 60,
          time_limit_seconds: 30,
          hard_capacity_kw: req.hard_capacity_kw ?? null,
          validation_passed: false,
          message: "Hard capacity limit cannot be satisfied by flexible loads.",
        },
        formulation_assumptions: "Hourly MILP constant-power dispatch.",
        background_demand_kw: ts.map(() => 240000),
        original_flexible_kw: ts.map(() => 20000),
        original_total_kw: ts.map(() => 260000),
        optimized_flexible_kw: ts.map(() => 0),
        optimized_total_kw: ts.map(() => 0),
        original_peak_kw: 368000,
        optimized_peak_kw: null,
        peak_reduction_kw: null,
        peak_reduction_pct: null,
        background_total_kwh: 5760000,
        original_total_kwh: 6240000,
        optimized_total_kwh: null,
        flexible_energy_preserved: false,
        device_comparisons: [],
        optimized_device_profiles: [],
      };
    }

    return {
      optimization_id: "opt-12345678",
      scenario_id: "scen-med",
      run_id: req.forecast_run_id,
      dataset_id: "uci_community_311_v1",
      scenario_level: req.scenario_level,
      forecast_origin: "2014-07-24T00:00:00",
      horizon_hours: 24,
      timestamps: ts,
      status: "optimal",
      is_valid_schedule: true,
      diagnostics: {
        solver_name: "HiGHS",
        status: "optimal",
        raw_lp_status: 1,
        raw_lp_status_label: "Optimal",
        raw_solution_status: 1,
        raw_solution_status_label: "Optimal",
        solve_time_seconds: 0.042,
        secondary_solve_time_seconds: 0.01,
        secondary_applied: true,
        binary_variable_count: 48,
        constraint_count: 72,
        time_limit_seconds: 30,
        hard_capacity_kw: req.hard_capacity_kw ?? null,
        validation_passed: true,
        message: "Global optimum verified.",
      },
      formulation_assumptions: "Hourly MILP constant-power dispatch.",
      background_demand_kw: ts.map((_, i) => (i === 18 ? 338000 : 230000)),
      original_flexible_kw: ts.map((_, i) => (i === 18 ? 30000 : 10000)),
      original_total_kw: ts.map((_, i) => (i === 18 ? 368000 : 240000)),
      optimized_flexible_kw: ts.map((_, i) => (i === 3 ? 30000 : 10000)),
      optimized_total_kw: ts.map((_, i) => (i === 18 ? 338000 : i === 3 ? 260000 : 240000)),
      original_peak_kw: 368000,
      optimized_peak_kw: 338000,
      peak_reduction_kw: 30000,
      peak_reduction_pct: 8.15,
      background_total_kwh: 5520000,
      original_total_kwh: 6000000,
      optimized_total_kwh: 6000000,
      flexible_energy_preserved: true,
      device_comparisons: [
        {
          device_id: "ev_fleet_01",
          device_type: "ev_charger",
          enabled: true,
          interruptible: false,
          rated_power_kw: 30000,
          required_energy_kwh: 60000,
          original_schedule: Array.from({ length: 24 }, (_, h) => (h === 18 || h === 19 ? 1 : 0)),
          optimized_schedule: Array.from({ length: 24 }, (_, h) => (h === 2 || h === 3 ? 1 : 0)),
          original_start_step: 18,
          optimized_start_step: 2,
          start_shift_hours: -16,
          delivered_energy_kwh: 60000,
        },
      ],
      optimized_device_profiles: [],
    };
  }

  public override async getForecastingMetrics(): Promise<ForecastingMetricsResponse> {
    return {
      selected_model: { model_name: "xgb_lr05_d4_n400_sub85_l1" },
      validation_models: [
        { model_name: "xgboost", wape_pct: 2.95, mae_kw: 5800 },
        { model_name: "seasonal_naive_24h", wape_pct: 6.1, mae_kw: 12100 },
      ],
      held_out_test_comparison: [
        {
          rank: 1,
          model_name: "xgb_lr05_d4_n400_sub85_l1",
          wape_pct: 3.051,
          mae_kw: 6404,
          rmse_kw: 11071,
          r2: 0.9827,
          mean_daily_peak_magnitude_error_kw: 8768,
          mean_daily_peak_timing_error_hours: 0.88,
        },
      ],
      dataset_splits: {
        train_rows: 18312,
        validation_rows: 3912,
        test_rows: 3912,
        train_start: "2012-01-08",
        train_end: "2014-02-08",
        validation_start: "2014-02-09",
        validation_end: "2014-07-21",
        test_start: "2014-07-22",
        test_end: "2014-12-31",
      },
      training_history: {
        model_version: "xgb_lr05_d4_n400_sub85_l1",
        total_rounds: 400,
        final_train_rmse_kw: 4705.6,
        final_val_rmse_kw: 5246.5,
        best_val_round: 400,
        best_val_rmse_kw: 5246.5,
        history: [
          { round: 1, train_rmse_kw: 55000, val_rmse_kw: 56000 },
          { round: 200, train_rmse_kw: 5200, val_rmse_kw: 5600 },
          { round: 400, train_rmse_kw: 4705.6, val_rmse_kw: 5246.5 },
        ],
      },
      error_analysis: {
        hourly: [
          { hour_of_day: 0, wape_pct: 2.5, mae_kw: 4200 },
          { hour_of_day: 18, wape_pct: 3.4, mae_kw: 8900 },
        ],
      },
    };
  }

  public override async getTestPredictions(
    window: "1d" | "7d" | "30d" | "all" = "7d"
  ): Promise<TestPredictionsResponse> {
    const ts = make24Timestamps("2014-07-22T00:00:00");
    return {
      model_name: "xgb_lr05_d4_n400_sub85_l1",
      total_points: 3912,
      window,
      points: ts.map((t, idx) => ({
        timestamp_start: t,
        actual_kw: 250000 + idx * 1000,
        predicted_kw: 249000 + idx * 1000,
        residual_kw: 1000,
        abs_error_kw: 1000,
      })),
      daily_errors: [
        {
          date: "2014-07-22",
          mae_kw: 6200,
          wape_pct: 2.9,
          peak_magnitude_error_kw: 7100,
          peak_timing_error_hours: 1,
        },
      ],
      residual_histogram: [
        { bin_label: "-5k..0k", bin_center_kw: -2500, count: 1400 },
        { bin_label: "0k..+5k", bin_center_kw: 2500, count: 1500 },
      ],
    };
  }

  public override async getOptimizationMetrics(): Promise<OptimizationMetricsResponse> {
    return {
      total_db_optimization_runs: 12,
      summary_by_method_and_level: [
        {
          scenario_level: "medium",
          method: "milp_forecast",
          is_deployable: true,
          mean_forecast_peak_reduction_kw: 30000,
          mean_realized_peak_reduction_kw: 28500,
          mean_shifted_energy_kwh: 120000,
        },
      ],
      summary_by_day: [],
    };
  }

  public override async getReport(reportId: string): Promise<ReportContentResponse> {
    return {
      report_id: reportId,
      title: `Report ${reportId}`,
      content_type: "text/markdown",
      content: `# ${reportId}\n\nVerified test content.`,
    };
  }
}

describe("GridSmart 4-Tab Application", () => {
  it("renders 4 primary navigation tabs and auto-loads Demand Forecasting as default", async () => {
    const mockClient = new MockGridSmartClient();
    render(<App customClient={mockClient} />);

    expect(screen.getByRole("button", { name: /Demand Forecasting/i })).toHaveAttribute(
      "aria-current",
      "page"
    );
    expect(screen.getByRole("button", { name: /Model Performance/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Peak Optimization/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Results & Reports/i })).toBeInTheDocument();

    expect(
      await screen.findByRole("heading", { name: /Electricity Demand Forecasting/i })
    ).toBeInTheDocument();
    expect((await screen.findAllByText(/368\.00 MW/)).length).toBeGreaterThan(0);
    expect(screen.getByText(/Next 24-Hour Forecast vs Actual/i)).toBeInTheDocument();
    expect(await screen.findByText(/Selected Day Accuracy \(WAPE\)/i)).toBeInTheDocument();
  });

  it("switches to Model Performance and displays split, training curve, and test predictions", async () => {
    const user = userEvent.setup();
    const mockClient = new MockGridSmartClient();
    render(<App customClient={mockClient} />);

    await user.click(screen.getByRole("button", { name: /Model Performance/i }));

    expect((await screen.findAllByText(/3\.05%/i)).length).toBeGreaterThan(0);
    expect((await screen.findAllByText(/0\.9827/)).length).toBeGreaterThan(0);
    expect(screen.getByText(/Training vs Validation RMSE Curve/i)).toBeInTheDocument();
    expect(screen.getByText(/400 boosting rounds/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /30 Days/i }));
    await waitFor(() => {
      expect(screen.getByText(/Actual vs Predicted Unseen Test Demand/i)).toBeInTheDocument();
    });
  });

  it("runs simplified 4-section Peak Optimization, Advanced Custom Device Builder, and handles infeasible states", async () => {
    const user = userEvent.setup();
    const mockClient = new MockGridSmartClient();
    render(<App customClient={mockClient} />);

    // Wait for default forecast to load
    await screen.findAllByText(/368\.00 MW/);

    await user.click(screen.getByRole("button", { name: /Peak Optimization/i }));

    // Medium (10%) is selected by default
    expect(screen.getByRole("button", { name: /Medium/i })).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: /Low/i }));
    expect(screen.getByRole("button", { name: /Low/i })).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: /Medium/i }));

    await user.click(screen.getByRole("button", { name: /Optimize Peak Demand/i }));

    expect((await screen.findAllByText(/8\.15%/)).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/368\.00 MW/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/338\.00 MW/).length).toBeGreaterThan(0);
    expect(screen.getByText(/0 Violations/i)).toBeInTheDocument();
    expect(screen.getAllByText(/EV Chargers/i).length).toBeGreaterThan(0);
    expect(mockClient.lastOptRequest?.fleet_mode).toBe("community_fleets");

    // Expand View Detailed Device Schedule
    await user.click(screen.getByText(/View Detailed Device Schedule/i));
    expect(screen.getAllByText("23:00").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /Download Schedule CSV/i })).toBeInTheDocument();

    // Verify Animated Simulation section controls & step-by-step playback
    expect(screen.getByRole("heading", { name: /Watch How Optimization Works/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Step Forward/i }));
    expect(screen.getByText(/Step 1 of 1 device groups/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /2x/i }));
    await user.click(screen.getByRole("button", { name: /Step Backward/i }));
    expect(screen.getByText(/Step 0 of 1 device groups/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Play Optimization/i }));
    await user.click(screen.getByRole("button", { name: /Pause/i }));
    await user.click(screen.getByRole("button", { name: /Restart/i }));

    // Verify 24-hour Complete Day Playback Simulator
    expect(screen.getByRole("heading", { name: /Simulate a Complete Day/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /^Before Optimization$/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /^After Optimization$/i })).toBeInTheDocument();

    // Open Advanced Settings -> enable Custom Device Builder and add a device
    await user.click(screen.getByText(/Advanced Settings/i));
    await user.click(screen.getByLabelText(/Use Custom Device \/ Fleet Builder/i));
    expect(await screen.findByText("sim_pump_001")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Add$/i }));
    expect(await screen.findByText("custom_ev_fleet_1")).toBeInTheDocument();

    // Test infeasible error state (must NOT display success KPIs)
    mockClient.forceInfeasible = true;
    await user.click(screen.getByRole("button", { name: /Optimize Peak Demand/i }));
    expect(await screen.findByText(/Optimization Failed \(INFEASIBLE\)/i)).toBeInTheDocument();
    expect(screen.queryByText(/338\.00 MW/)).not.toBeInTheDocument();
  });

  it("displays Results & Reports tables and handles network outage recovery", async () => {
    const user = userEvent.setup();
    const netClient = new MockGridSmartClient();
    let failBoot = true;
    netClient.getDatasets = async () => {
      if (failBoot) {
        throw new TypeError("Failed to fetch");
      }
      return {
        total: 1,
        limit: 20,
        offset: 0,
        items: [
          {
            dataset_id: "uci_community_311_v1",
            dataset_name: "UCI 311",
            source_name: "UCI",
            timezone: "UTC",
            timestamp_convention: "hour_start",
            power_unit: "kW",
            energy_unit: "kWh",
            resolution_minutes: 60,
            customer_count: 311,
            start_timestamp: "2012-01-01T00:00:00",
            end_timestamp: "2014-12-31T23:00:00",
            row_count: 26304,
            is_simulated_community: false,
          },
        ],
      };
    };

    render(<App customClient={netClient} />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Failed to fetch/i);

    failBoot = false;
    await user.click(screen.getByRole("button", { name: /Retry/i }));
    await screen.findAllByText(/368\.00 MW/);

    await user.click(screen.getByRole("button", { name: /Results & Reports/i }));
    expect((await screen.findAllByText(/0\.9827/)).length).toBeGreaterThan(0);
    expect(screen.getByText(/milp_forecast/i)).toBeInTheDocument();
  });
});
