export interface GridFlatCell {
  flat_id: string;
  flat_number: string;
  floor_number: number;
  flat_type: string;
  house_area_sqft: number;
  resident_name: string;
  occupants: number;
  sanctioned_load_kw: number;
  maximum_allowed_load_kw: number;
  schedule_change_required: boolean;
  meter_status: string;
  actual_kw: number | null;
  predicted_kw: number;
  original_scheduled_kw: number;
  optimized_scheduled_kw: number;
  display_kw: number | null;
  capacity_utilization_pct: number | null;
  active_appliances: number;
  status_color: "low" | "normal" | "high" | "very_high" | "unavailable";
  matches_filter: boolean;
}

export interface BuildingGridResponse {
  building_name: string;
  floors: number;
  flats_per_floor: number;
  total_flats: number;
  configured_grid_capacity_kw: number;
  selected_date: string;
  hour: number;
  mode: string;
  actuals_available: boolean;
  building_hour_kw: number | null;
  building_day_peak_kw: number | null;
  status_counts: Record<string, number>;
  schedule_change_flats_count: number;
  total_appliances: number;
  is_synthetic: boolean;
  cells: GridFlatCell[];
}

export interface FinalForecastPoint {
  timestamp: string;
  hour: string;
  predicted_kw: number;
  actual_kw: number | null;
}

export interface MultiHorizonEvalRow {
  horizon_days: number;
  windows: number;
  mae_kw: number;
  rmse_kw: number;
  wape_pct: number;
  r2_score: number | null;
}

export interface FinalForecastResponse {
  scope: "building" | "flat";
  target_id: string;
  forecast_date: string;
  date_category: string;
  last_historical_date?: string;
  days_beyond_dataset?: number;
  horizon_tier?: "historical" | "short_term" | "medium_term" | "long_term";
  reliability_note?: string;
  status_message?: string | null;
  predicted_daily_kwh?: number;
  historical_reference_metrics?: Record<string, number | string> | null;
  multi_horizon_eval?: MultiHorizonEvalRow[] | null;
  has_actuals: boolean;
  is_synthetic: boolean;
  disclaimer: string;
  predictions: FinalForecastPoint[];
  predicted_peak_kw: number;
  predicted_peak_hour: string;
  actual_peak_kw: number | null;
  actual_peak_hour: string | null;
  peak_magnitude_diff_kw: number | null;
  peak_timing_diff_hours: number | null;
  mae_kw: number | null;
  rmse_kw: number | null;
  mape_pct: number | null;
  wape_pct: number | null;
  r2_score: number | null;
}

export interface FinalFlatProfileResponse {
  is_synthetic: boolean;
  flat: {
    flat_id: string;
    flat_number: string;
    building_name: string;
    floor_number: number;
    flat_type: string;
    house_area_sqft: number;
    carpet_area_sqft: number;
    occupants: number;
    resident_name: string;
    resident_phone_number: string;
    resident_email_id: string;
    meter_id: string;
    meter_status: string;
    sanctioned_load_kw: number;
    maximum_allowed_load_kw: number;
    total_connected_load_kw: number;
  };
  consumption_summary: {
    selected_date: string;
    selected_hour: string;
    selected_hour_kw: number | null;
    daily_kwh: number;
    weekly_kwh: number;
    monthly_kwh: number;
    max_recorded_hourly_kw: number;
    avg_hourly_kw: number;
    predicted_peak_kw: number;
    predicted_peak_hour: string;
    daily_kwh_per_sqft: number;
  };
  forecast_comparison: {
    predictions: FinalForecastPoint[];
    has_actuals: boolean;
    predicted_peak_kw: number;
    predicted_peak_hour: string;
    actual_peak_kw: number | null;
    actual_peak_hour: string | null;
    peak_magnitude_diff_kw: number | null;
    peak_timing_diff_hours: number | null;
    mae_kw: number | null;
    rmse_kw: number | null;
    mape_pct: number | null;
    wape_pct: number | null;
    r2_score: number | null;
  };
  historical_daily_series: Array<{
    date: string;
    daily_kwh: number;
    peak_kw: number;
  }>;
  held_out_evaluation: Record<string, unknown> | null;
  appliances: Array<{
    device_id: string;
    appliance_name: string;
    category: string;
    quantity: number;
    rated_power_kw: number;
    typical_operating_hours: number;
    simulated_daily_kwh: number;
    is_flexible: boolean;
    is_interruptible: boolean;
    active_at_selected_hour: boolean;
    allowed_window: string;
    eligibility_status: string;
  }>;
  appliance_breakdown: Array<{
    appliance_name: string;
    simulated_kwh: number;
    share_pct: number;
  }>;
  optimization_recommendations: FinalRecommendation[];
  previous_recommendations: Array<{
    optimization_id: string;
    forecast_date: string;
    created_at: string;
    appliance_name: string;
    original_time: string;
    earlier_optimized_time?: string;
    recommended_time: string;
    required_energy_kwh: number;
    constraint_status: string;
  }>;
  notification_history: EmailSendResult[];
  before_after_series: Array<{ hour: string; before_kw: number; after_kw: number }>;
  peer_comparison: {
    this_flat_daily_kwh: number;
    previous_day_kwh: number;
    similar_size_avg_kwh: number;
    same_flat_type_avg_kwh: number;
  };
}

export interface FinalRecommendation {
  request_id: string;
  flat_id: string;
  flat_number: string;
  floor_number: number;
  resident_name: string;
  device_id: string;
  appliance_name: string;
  category: string;
  power_kw: number;
  is_interruptible: boolean;
  was_shifted: boolean;
  original_slots: number[];
  recommended_slots: number[];
  original_time: string;
  recommended_time: string;
  required_duration_hours: number;
  required_energy_kwh: number;
  delivered_energy_kwh: number;
  shifted_energy_kwh: number;
  constraint_status: string;
}

export interface FinalOptimizationResponse {
  optimization_id: string;
  forecast_date: string;
  uses_simulated_future_schedules?: boolean;
  forecast_days_beyond_dataset?: number;
  objective: string;
  status: string;
  solve_time_seconds: number;
  is_valid: boolean;
  constraint_violations: string[];
  original_peak_kw: number;
  optimized_peak_kw: number;
  peak_reduction_kw: number;
  peak_reduction_pct: number;
  total_energy_before_kwh: number;
  total_energy_after_kwh: number;
  energy_conserved: boolean;
  flexibility_level: string;
  flexibility_share_pct: number;
  selected_flexible_energy_kwh: number;
  total_daily_energy_kwh: number;
  flats_with_schedule_changes: number;
  appliances_considered: number;
  appliances_rescheduled: number;
  appliances_unchanged: number;
  hourly_timestamps: string[];
  fixed_background_kw: number[];
  original_flexible_kw: number[];
  optimized_flexible_kw: number[];
  original_total_kw: number[];
  optimized_total_kw: number[];
  device_recommendations: FinalRecommendation[];
  allowed_email_recipients: string[];
  is_synthetic: boolean;
}

export interface EmailSendResult {
  log_id: string;
  timestamp_utc: string;
  recipient_email: string;
  flat_number: string;
  appliance_name: string;
  request_id: string;
  subject: string;
  status: string;
  submitted_to_smtp: boolean;
  delivery_confirmed: boolean;
  detail: string;
}

export interface SendAllEmailResponse {
  status: string;
  recipients_targeted: number;
  sent_count: number;
  duplicate_count: number;
  failed_count: number;
  flat_assignments: Record<string, string>;
  subject: string;
  body_preview: string;
  html_preview: string;
  results: EmailSendResult[];
}

export interface PreviewAllEmailResponse {
  optimization_id: string;
  recipients: string[];
  flat_assignments: Record<string, string>;
  shifted_flats: string[];
  preview_flat_number: string;
  shifted_appliances_count: number;
  flats_notified_count: number;
  subject: string;
  body: string;
  html_body: string;
}

const BASE = (import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {};
  if (init?.body) headers["Content-Type"] = "application/json";
  try {
    const token = window.sessionStorage.getItem("gridsmart_token");
    if (token) headers["Authorization"] = `Bearer ${token}`;
  } catch {
    /* ignore storage restriction */
  }
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { ...headers, ...(init?.headers as Record<string, string> | undefined) },
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`HTTP ${res.status}: ${txt}`);
  }
  return (await res.json()) as T;
}

export interface FinalAuthSession {
  authenticated: boolean;
  email: string;
  role: "admin" | "resident";
  flat_id: string | null;
  flat_number: string | null;
  resident_name: string;
  session_token: string;
}

export interface LiveHistoryPoint {
  tick: number;
  time_label: string;
  timestamp_utc: string;
  sim_hour: string;
  current_kw: number;
  predicted_kw: number;
  expected_optimized_kw: number | null;
  unexpected_surge_kw: number | null;
  diff_kw: number;
  diff_pct: number;
  is_unexpected_surge: boolean;
}

export interface VirtualMeterReading {
  flat_id: string;
  flat_number: string;
  floor_number: number;
  meter_id: string;
  timestamp: string;
  power_kw: number;
  energy_kwh: number;
  live_accumulated_kwh: number;
  cumulative_kwh: number;
  voltage_v: number;
  current_a: number;
  frequency_hz: number;
  power_factor: number;
  active_appliances: number;
  is_surge_contributor: boolean;
  meter_status: string;
  source: string;
  is_simulated: boolean;
  appliance_states?: Array<{
    device_id: string;
    appliance_name: string;
    category: string;
    rated_power_kw: number;
    is_flexible: boolean;
    status: string;
    active: boolean;
  }>;
}

export interface LiveAvailabilityResponse {
  available: boolean;
  message: string | null;
  current_date_ist: string;
  required_reference_date: string;
  forecast_reference_date: string | null;
  forecast_target_date: string | null;
  current_datetime_ist: string;
}

export interface LiveMonitoringSnapshot {
  is_simulated: boolean;
  source: string;
  transport_mode: string;
  storage_backend: string;
  running: boolean;
  interval_seconds: number;
  tick: number;
  sim_date: string;
  sim_hour: string;
  monitoring_time: string;
  current_datetime_ist?: string;
  live_available?: boolean;
  availability_message?: string | null;
  forecast_reference_date?: string | null;
  forecast_target_date?: string | null;
  active_meters: number;
  current_kw: number;
  predicted_kw: number;
  expected_optimized_kw: number | null;
  diff_kw: number;
  diff_pct: number;
  is_unexpected_surge: boolean;
  optimization_status: string;
  last_optimization: {
    optimization_id: string;
    original_peak_kw: number;
    optimized_peak_kw: number;
    peak_reduction_kw: number;
    peak_reduction_pct: number;
    appliances_rescheduled: number;
    flats_with_schedule_changes: number;
  } | null;
  latest_recommendations: Array<{
    request_id: string;
    flat_id: string;
    flat_number: string;
    appliance_name: string;
    power_kw: number;
    original_time: string;
    earlier_optimized_time?: string;
    recommended_time: string;
  }>;
  email_status: {
    status: string;
    sent_count: number;
    duplicate_count: number;
    failed_count: number;
    recipients_targeted: number;
    timestamp_utc: string;
    results: EmailSendResult[];
  } | null;
  history: LiveHistoryPoint[];
  meters?: VirtualMeterReading[];
}

export interface ResidentLivePayload {
  is_simulated: boolean;
  source: string;
  monitoring_time: string;
  sim_date: string;
  sim_hour: string;
  optimization_status: string;
  flat_reading: VirtualMeterReading | null;
  recommendations: FinalRecommendation[];
  email_status: LiveMonitoringSnapshot["email_status"];
}

export const finalApi = {
  login: (email: string, password: string, mode: "auto" | "admin" | "resident" = "auto") =>
    req<FinalAuthSession>("/api/v1/final/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password, mode }),
    }),
  residentLogin: (flatNumber: string, password: string) =>
    req<FinalAuthSession>("/api/v1/final/auth/resident-login", {
      method: "POST",
      body: JSON.stringify({ flat_number: flatNumber, password }),
    }),
  getMyResidentProfile: (selectedDate = "2026-05-15", hour = 19) =>
    req<FinalFlatProfileResponse>(
      `/api/v1/final/resident/me/profile?selected_date=${encodeURIComponent(selectedDate)}&hour=${hour}`
    ),
  updateMyResidentProfile: (body: {
    resident_name: string;
    resident_phone_number: string;
    resident_email_id: string;
    occupants: number;
  }) =>
    req<{ status: string; profile: Record<string, unknown> }>("/api/v1/final/resident/me/profile", {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  updateMyResidentAppliances: (
    appliances: Array<{
      device_id: string;
      quantity: number;
      rated_power_kw: number;
      typical_operating_hours: number;
      is_flexible: boolean;
    }>
  ) =>
    req<{ status: string; appliances: unknown[] }>("/api/v1/final/resident/me/appliances", {
      method: "PATCH",
      body: JSON.stringify({ appliances }),
    }),
  downloadResidentReportPdf: async (forecastDate: string) => {
    const headers: Record<string, string> = {};
    try {
      const token = window.sessionStorage.getItem("gridsmart_token");
      if (token) headers["Authorization"] = `Bearer ${token}`;
    } catch {
      /* ignore */
    }
    const res = await fetch(
      `${BASE}/api/v1/final/resident/me/report.pdf?forecast_date=${encodeURIComponent(forecastDate)}`,
      { headers }
    );
    if (!res.ok) throw new Error(`HTTP ${res.status}: Failed to download PDF report`);
    return await res.blob();
  },
  getBuildingGrid: (params: {
    selected_date: string;
    hour: number;
    mode: string;
    floor?: string;
    status_filter?: string;
    schedule_change_only?: boolean;
    high_demand_only?: boolean;
    search?: string;
  }) => {
    const q = new URLSearchParams();
    q.set("selected_date", params.selected_date);
    q.set("hour", String(params.hour));
    q.set("mode", params.mode);
    if (params.floor && params.floor !== "ALL") q.set("floor", params.floor);
    if (params.status_filter && params.status_filter !== "ALL") q.set("status_filter", params.status_filter);
    if (params.schedule_change_only) q.set("schedule_change_only", "true");
    if (params.high_demand_only) q.set("high_demand_only", "true");
    if (params.search) q.set("search", params.search);
    return req<BuildingGridResponse>(`/api/v1/final/building-grid?${q.toString()}`);
  },
  getFlatProfile: (flatId: string, selectedDate = "2026-05-15", hour = 19) =>
    req<FinalFlatProfileResponse>(
      `/api/v1/final/flats/${encodeURIComponent(flatId)}?selected_date=${encodeURIComponent(selectedDate)}&hour=${hour}`
    ),
  generateForecast: (
    body: { scope: "building" | "flat"; target_id?: string | null; forecast_date: string },
    signal?: AbortSignal
  ) =>
    req<FinalForecastResponse>("/api/v1/final/forecasts", {
      method: "POST",
      body: JSON.stringify(body),
      signal,
    }),
  getModelPerformance: (flatId?: string) =>
    req<Record<string, unknown>>(
      `/api/v1/final/model-performance${flatId ? `?flat_id=${encodeURIComponent(flatId)}` : ""}`
    ),
  optimize: (
    body: {
      forecast_date: string;
      allowed_floors?: number[] | null;
      allowed_categories?: string[] | null;
      flexibility_level?: "default" | "low" | "medium" | "high" | "custom";
      custom_flexibility_pct?: number | null;
    },
    signal?: AbortSignal
  ) =>
    req<FinalOptimizationResponse>("/api/v1/final/optimize", {
      method: "POST",
      body: JSON.stringify(body),
      signal,
    }),
  previewAllEmails: (flatNumber?: string) =>
    req<PreviewAllEmailResponse>(
      `/api/v1/final/email/preview-all${
        flatNumber ? `?flat_number=${encodeURIComponent(flatNumber)}` : ""
      }`
    ),
  sendAllEmails: (flatAssignments?: Record<string, string>, allowDuplicate = false) =>
    req<SendAllEmailResponse>("/api/v1/final/email/send-all", {
      method: "POST",
      body: JSON.stringify({
        flat_assignments: flatAssignments ?? null,
        allow_duplicate: allowDuplicate,
      }),
    }),
  sendFlatEmail: (body: { flat_number: string; recipient_email: string; allow_duplicate?: boolean }) =>
    req<EmailSendResult>("/api/v1/final/email/send-flat", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  previewEmail: (requestId: string) =>
    req<{ request_id: string; subject: string; body: string }>(
      `/api/v1/final/email/preview?request_id=${encodeURIComponent(requestId)}`
    ),
  sendEmail: (body: { request_id: string; recipient_email: string; allow_duplicate?: boolean }) =>
    req<EmailSendResult>("/api/v1/final/email/send", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getEmailLogs: () => req<{ logs: EmailSendResult[] }>("/api/v1/final/email/logs"),
  downloadUrl: (reportId: string, fmt: "csv" | "xlsx") =>
    `${BASE}/api/v1/final/reports/${encodeURIComponent(reportId)}/download?fmt=${fmt}`,
  flexibleDevicesPdfUrl: (forecastDate?: string) =>
    `${BASE}/api/v1/final/reports/flexible-devices.pdf${
      forecastDate ? `?forecast_date=${encodeURIComponent(forecastDate)}` : ""
    }`,
  demandForecastPdfUrl: (params: {
    scope: "building" | "flat";
    target_id?: string | null;
    forecast_date: string;
  }) => {
    const q = new URLSearchParams({
      scope: params.scope,
      forecast_date: params.forecast_date,
    });
    if (params.target_id) q.set("target_id", params.target_id);
    return `${BASE}/api/v1/final/reports/demand-forecast.pdf?${q.toString()}`;
  },
  getLiveSnapshot: () => req<LiveMonitoringSnapshot>("/api/v1/final/live/snapshot"),
  getLiveAvailability: (selectedDate?: string) =>
    req<LiveAvailabilityResponse>(
      `/api/v1/final/live/availability${
        selectedDate ? `?selected_date=${encodeURIComponent(selectedDate)}` : ""
      }`
    ),
  setLiveForecastSelection: (referenceDate: string, targetDate: string) =>
    req<LiveAvailabilityResponse>("/api/v1/final/live/forecast-selection", {
      method: "POST",
      body: JSON.stringify({ reference_date: referenceDate, target_date: targetDate }),
    }),
  getLiveMeterDetail: (flatId: string) =>
    req<VirtualMeterReading>(`/api/v1/final/live/meters/${encodeURIComponent(flatId)}`),
  startLive: () => req<{ running: boolean }>("/api/v1/final/live/start", { method: "POST" }),
  stopLive: () => req<{ running: boolean }>("/api/v1/final/live/stop", { method: "POST" }),
  triggerLiveSurge: (durationTicks = 6) =>
    req<{ status: string; duration_ticks: number }>(
      `/api/v1/final/live/surge?duration_ticks=${durationTicks}`,
      { method: "POST" }
    ),
  triggerLiveLowerDemand: (durationTicks = 4) =>
    req<{ status: string; duration_ticks: number }>(
      `/api/v1/final/live/lower-demand?duration_ticks=${durationTicks}`,
      { method: "POST" }
    ),
  setLiveContext: (simDate: string, simHour = 19) =>
    req<LiveMonitoringSnapshot>("/api/v1/final/live/context", {
      method: "POST",
      body: JSON.stringify({ sim_date: simDate, sim_hour: simHour }),
    }),
  liveWsUrl: () => `${BASE.replace(/^http/, "ws")}/api/v1/final/ws/live`,
  residentLiveWsUrl: (token: string) =>
    `${BASE.replace(/^http/, "ws")}/api/v1/final/ws/resident-live?token=${encodeURIComponent(token)}`,
};
