export interface SocietyBuildingCard {
  building_id: string;
  building_name: string;
  floors: number;
  flats: number;
  participating_flats: number;
  configured_capacity_kw: number;
  common_area_meter_id: string;
  daily_kwh: number;
  peak_kw: number;
  common_area_kwh: number;
}

export interface SocietyOverviewResponse {
  environment: string;
  is_synthetic: boolean;
  disclaimer: string;
  society_id: string;
  society_name: string;
  total_buildings: number;
  total_flats: number;
  total_appliances: number;
  flexible_appliances: number;
  connected_meters: number;
  configured_grid_capacity_kw: number;
  active_date: string;
  daily_consumption_kwh: number;
  peak_demand_kw: number;
  common_area_daily_kwh: number;
  optimization_participation_flats: number;
  optimization_participation_pct: number;
  latest_cost_savings_inr: number | null;
  buildings: SocietyBuildingCard[];
  hourly_profile: Array<{
    timestamp: string;
    hour: string;
    total_kw: number;
    flats_kw: number;
    common_area_kw: number;
  }>;
}

export interface FlatListItem {
  flat_id: string;
  building_id: string;
  building_name: string;
  floor_number: number;
  flat_number: string;
  resident_name: string;
  flat_type: string;
  floor_area_sqft: number;
  occupants: number;
  appliance_count: number;
  flexible_appliance_count: number;
  daily_kwh: number;
  optimization_participation: boolean;
  meter_status: string;
}

export interface FlatProfileResponse {
  is_synthetic: boolean;
  contact_disclaimer: string;
  flat: {
    flat_id: string;
    flat_number: string;
    building_name: string;
    floor_number: number;
    flat_type: string;
    floor_area_sqft: number;
    occupants: number;
    occupancy_status: string;
    sanctioned_load_kw: number;
    maximum_allowed_load_kw: number;
    optimization_participation: boolean;
  };
  resident: {
    resident_id: string;
    resident_name: string;
    phone_number: string;
    email_id: string;
    family_members: number;
    optimization_consent: boolean;
    notification_preference: string;
  };
  meter: {
    meter_id: string;
    meter_type: string;
    meter_status: string;
    interval_minutes: number;
  };
  consumption: {
    daily_kwh: number;
    weekly_kwh: number;
    monthly_kwh: number;
    estimated_daily_charge_inr: number;
  };
  appliances: Array<{
    device_id: string;
    device_name: string;
    category: string;
    quantity: number;
    rated_power_kw: number;
    operating_power_kw: number;
    duration_hours: number;
    required_energy_kwh: number;
    is_flexible: boolean;
    is_interruptible: boolean;
    allowed_window: string;
    consent: boolean;
  }>;
  historical_series: Array<{ timestamp: string; hour: string; power_kw: number }>;
  predicted_series: Array<{ timestamp: string; hour: string; predicted_kw: number }>;
  optimization_recommendations: SocietyDeviceRecommendation[];
  estimated_cost_savings_inr: number;
}

export interface SocietyForecastResponse {
  scope: string;
  target_id: string;
  forecast_date: string;
  execution_mode?: string;
  is_synthetic: boolean;
  disclaimer: string;
  peak_kw: number;
  peak_hour: string;
  avg_kw: number;
  total_kwh: number;
  historical: Array<{ hour: string; actual_kw: number }>;
  predictions: Array<{
    timestamp: string;
    hour: string;
    predicted_kw: number;
    actual_kw?: number | null;
  }>;
}

export interface SocietyDeviceRecommendation {
  request_id: string;
  building_id: string;
  building_name: string;
  flat_id: string;
  flat_number: string;
  resident_name: string;
  device_id: string;
  device_name: string;
  device_category: string;
  power_kw: number;
  is_interruptible: boolean;
  optimization_consent: boolean;
  was_shifted: boolean;
  original_slots: number[];
  recommended_slots: number[];
  original_intervals: string;
  recommended_intervals: string;
  original_energy_kwh: number;
  delivered_energy_kwh: number;
  shifted_energy_kwh: number;
  original_cost_inr: number;
  optimized_cost_inr: number;
  estimated_cost_savings_inr: number;
  constraint_satisfied: boolean;
}

export interface SocietyNotification {
  notification_id: string;
  flat_number: string;
  resident_name: string;
  device_name: string;
  recommended_time: string;
  estimated_savings_inr: number;
  delivery_mode: string;
  actually_sent: boolean;
  status: string;
  message: string;
}

export interface SocietyOptimizationResponse {
  optimization_id: string;
  forecast_date: string;
  mode: "peak" | "cost" | "balanced";
  status: string;
  solve_time_seconds: number;
  is_valid: boolean;
  constraint_violations: string[];
  original_peak_kw: number;
  optimized_peak_kw: number;
  peak_reduction_kw: number;
  peak_reduction_pct: number;
  original_cost_inr: number;
  optimized_cost_inr: number;
  cost_savings_inr: number;
  cost_savings_pct: number;
  total_energy_before_kwh: number;
  total_energy_after_kwh: number;
  participating_flats: number;
  total_eligible_devices: number;
  rescheduled_devices: number;
  hourly_timestamps: string[];
  tariff_rates_inr: number[];
  fixed_background_kw: number[];
  original_flexible_kw: number[];
  optimized_flexible_kw: number[];
  original_total_kw: number[];
  optimized_total_kw: number[];
  building_summaries: Array<{
    building_id: string;
    building_name: string;
    devices_count: number;
    rescheduled_count: number;
    original_cost_inr: number;
    optimized_cost_inr: number;
    cost_savings_inr: number;
  }>;
  device_recommendations: SocietyDeviceRecommendation[];
  notifications: SocietyNotification[];
  is_synthetic: boolean;
}

const BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

async function reqJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {};
  if (init?.body) {
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: { ...headers, ...(init?.headers as Record<string, string> | undefined) },
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`HTTP ${res.status}: ${txt}`);
  }
  return (await res.json()) as T;
}

export const societyApi = {
  getOverview: (selectedDate?: string) =>
    reqJson<SocietyOverviewResponse>(
      `/api/v1/society/overview${selectedDate ? `?selected_date=${encodeURIComponent(selectedDate)}` : ""}`
    ),
  listFlats: (params: {
    building?: string;
    floor?: string;
    flat_type?: string;
    participation?: string;
    search?: string;
  }) => {
    const q = new URLSearchParams();
    if (params.building && params.building !== "ALL") q.set("building", params.building);
    if (params.floor && params.floor !== "ALL") q.set("floor", params.floor);
    if (params.flat_type && params.flat_type !== "ALL") q.set("flat_type", params.flat_type);
    if (params.participation === "yes") q.set("participation", "true");
    if (params.participation === "no") q.set("participation", "false");
    if (params.search) q.set("search", params.search);
    const qs = q.toString();
    return reqJson<{ total: number; reference_date: string; flats: FlatListItem[] }>(
      `/api/v1/society/flats${qs ? `?${qs}` : ""}`
    );
  },
  getFlatProfile: (flatId: string) =>
    reqJson<FlatProfileResponse>(`/api/v1/society/flats/${encodeURIComponent(flatId)}`),
  generateForecast: (body: { scope: string; target_id?: string | null; forecast_date: string }) =>
    reqJson<SocietyForecastResponse>("/api/v1/society/forecasts", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getModelPerformance: () => reqJson<Record<string, unknown>>("/api/v1/society/model-performance"),
  optimize: (body: {
    forecast_date: string;
    mode: "peak" | "cost" | "balanced";
    allowed_buildings?: string[] | null;
    allowed_categories?: string[] | null;
    grid_capacity_kw?: number | null;
  }) =>
    reqJson<SocietyOptimizationResponse>("/api/v1/society/optimize", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getReports: () => reqJson<Record<string, unknown>>("/api/v1/society/reports"),
  downloadReportUrl: (reportId: string, fmt: "csv" | "xlsx") =>
    `${BASE_URL}/api/v1/society/reports/${encodeURIComponent(reportId)}/download?fmt=${fmt}`,
};
