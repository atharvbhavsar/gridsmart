import type {
  CreateForecastRequest,
  CreateOptimizationRunRequest,
  DatasetListResponse,
  DeviceCreateRequest,
  DeviceListResponse,
  DeviceResponse,
  DeviceUpdateRequest,
  ErrorResponse,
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
} from "../types/api";

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly requestId?: string;

  constructor(status: number, code: string, message: string, requestId?: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

const DEFAULT_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";

export class GridSmartApiClient {
  private readonly baseUrl: string;
  private apiKey?: string;

  constructor(baseUrl: string = DEFAULT_BASE_URL, apiKey?: string) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.apiKey = apiKey;
  }

  public setApiKey(key?: string): void {
    this.apiKey = key?.trim() ? key.trim() : undefined;
  }

  private async request<T>(
    path: string,
    init: RequestInit = {},
    signal?: AbortSignal
  ): Promise<T> {
    const headers = new Headers(init.headers);
    if (init.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (this.apiKey) {
      headers.set("X-API-Key", this.apiKey);
    }

    const res = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers,
      signal,
    });

    if (res.status === 204) {
      return undefined as T;
    }

    const text = await res.text();
    let parsed: unknown = null;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = text;
      }
    }

    if (!res.ok) {
      if (parsed && typeof parsed === "object" && "error_code" in parsed && "message" in parsed) {
        const err = parsed as ErrorResponse;
        throw new ApiClientError(res.status, err.error_code, err.message, err.request_id);
      }
      throw new ApiClientError(
        res.status,
        `HTTP_${res.status}`,
        typeof parsed === "string" && parsed ? parsed : `Request failed with status ${res.status}`
      );
    }

    return parsed as T;
  }

  getHealth(signal?: AbortSignal): Promise<HealthResponse> {
    return this.request<HealthResponse>("/health", {}, signal);
  }

  getReady(signal?: AbortSignal): Promise<ReadyResponse> {
    return this.request<ReadyResponse>("/ready", {}, signal);
  }

  getDatasets(limit = 50, offset = 0, signal?: AbortSignal): Promise<DatasetListResponse> {
    return this.request<DatasetListResponse>(
      `/api/v1/datasets?limit=${limit}&offset=${offset}`,
      {},
      signal
    );
  }

  getHistory(
    params: {
      dataset_id?: string;
      start_timestamp?: string;
      end_timestamp?: string;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal
  ): Promise<HistoryListResponse> {
    const qs = new URLSearchParams();
    if (params.dataset_id) qs.set("dataset_id", params.dataset_id);
    if (params.start_timestamp) qs.set("start_timestamp", params.start_timestamp);
    if (params.end_timestamp) qs.set("end_timestamp", params.end_timestamp);
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    if (params.offset !== undefined) qs.set("offset", String(params.offset));
    return this.request<HistoryListResponse>(`/api/v1/history?${qs.toString()}`, {}, signal);
  }

  createForecast(req: CreateForecastRequest, signal?: AbortSignal): Promise<ForecastResponse> {
    return this.request<ForecastResponse>(
      "/api/v1/forecasts",
      { method: "POST", body: JSON.stringify(req) },
      signal
    );
  }

  getForecast(runId: string, signal?: AbortSignal): Promise<ForecastResponse> {
    return this.request<ForecastResponse>(
      `/api/v1/forecasts/${encodeURIComponent(runId)}`,
      {},
      signal
    );
  }

  getForecastPeaks(
    runId: string,
    capacityKw?: number | null,
    signal?: AbortSignal
  ): Promise<PeakAnalysisResult> {
    const query = capacityKw != null ? `?capacity_kw=${capacityKw}` : "";
    return this.request<PeakAnalysisResult>(
      `/api/v1/forecasts/${encodeURIComponent(runId)}/peaks${query}`,
      {},
      signal
    );
  }

  listDevices(
    params: { dataset_id?: string; device_type?: string; enabled?: boolean; limit?: number; offset?: number } = {},
    signal?: AbortSignal
  ): Promise<DeviceListResponse> {
    const qs = new URLSearchParams();
    if (params.dataset_id) qs.set("dataset_id", params.dataset_id);
    if (params.device_type) qs.set("device_type", params.device_type);
    if (params.enabled !== undefined) qs.set("enabled", String(params.enabled));
    qs.set("limit", String(params.limit ?? 200));
    qs.set("offset", String(params.offset ?? 0));
    return this.request<DeviceListResponse>(`/api/v1/devices?${qs.toString()}`, {}, signal);
  }

  createDevice(req: DeviceCreateRequest, signal?: AbortSignal): Promise<DeviceResponse> {
    return this.request<DeviceResponse>(
      "/api/v1/devices",
      { method: "POST", body: JSON.stringify(req) },
      signal
    );
  }

  updateDevice(
    deviceId: string,
    req: DeviceUpdateRequest,
    signal?: AbortSignal
  ): Promise<DeviceResponse> {
    return this.request<DeviceResponse>(
      `/api/v1/devices/${encodeURIComponent(deviceId)}`,
      { method: "PATCH", body: JSON.stringify(req) },
      signal
    );
  }

  deleteDevice(deviceId: string, signal?: AbortSignal): Promise<void> {
    return this.request<void>(
      `/api/v1/devices/${encodeURIComponent(deviceId)}`,
      { method: "DELETE" },
      signal
    );
  }

  createOptimizationRun(
    req: CreateOptimizationRunRequest,
    signal?: AbortSignal
  ): Promise<OptimizationResult> {
    return this.request<OptimizationResult>(
      "/api/v1/optimization-runs",
      { method: "POST", body: JSON.stringify(req) },
      signal
    );
  }

  getForecastingMetrics(signal?: AbortSignal): Promise<ForecastingMetricsResponse> {
    return this.request<ForecastingMetricsResponse>("/api/v1/metrics/forecasting", {}, signal);
  }

  getTestPredictions(
    window: "1d" | "7d" | "30d" | "all" = "7d",
    signal?: AbortSignal
  ): Promise<TestPredictionsResponse> {
    return this.request<TestPredictionsResponse>(
      `/api/v1/metrics/test-predictions?window=${encodeURIComponent(window)}`,
      {},
      signal
    );
  }

  getOptimizationMetrics(signal?: AbortSignal): Promise<OptimizationMetricsResponse> {
    return this.request<OptimizationMetricsResponse>("/api/v1/metrics/optimization", {}, signal);
  }

  getReport(reportId: string, signal?: AbortSignal): Promise<ReportContentResponse> {
    return this.request<ReportContentResponse>(
      `/api/v1/reports/${encodeURIComponent(reportId)}`,
      {},
      signal
    );
  }
}

export const apiClient = new GridSmartApiClient();
