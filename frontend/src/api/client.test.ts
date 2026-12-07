import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClientError, GridSmartApiClient } from "./client";

describe("GridSmartApiClient endpoint contracts & error handling", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function mockJsonFetch(status: number, body: unknown) {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: status >= 200 && status < 300,
      status,
      text: async () => (status === 204 ? "" : JSON.stringify(body)),
    });
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  it("calls all expected Module 14 REST endpoints with query params, headers, and bodies", async () => {
    const fetchMock = mockJsonFetch(200, { ok: true });
    const client = new GridSmartApiClient("http://127.0.0.1:8000", "secret-token");

    await client.getHealth();
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/health",
      expect.objectContaining({ headers: expect.any(Headers) })
    );
    const sentHeaders = (fetchMock.mock.calls[0]?.[1] as RequestInit).headers as Headers;
    expect(sentHeaders.get("X-API-Key")).toBe("secret-token");

    await client.getReady();
    expect(fetchMock).toHaveBeenLastCalledWith("http://127.0.0.1:8000/ready", expect.any(Object));

    await client.getDatasets(15, 5);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/datasets?limit=15&offset=5",
      expect.any(Object)
    );

    await client.getHistory({
      dataset_id: "ds_1",
      start_timestamp: "2014-07-21T00:00:00",
      end_timestamp: "2014-07-21T23:00:00",
      limit: 24,
      offset: 0,
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/history?dataset_id=ds_1&start_timestamp=2014-07-21T00%3A00%3A00&end_timestamp=2014-07-21T23%3A00%3A00&limit=24&offset=0",
      expect.any(Object)
    );

    await client.createForecast({
      forecast_origin: "2014-07-22T00:00:00",
      dataset_id: "ds_1",
      execution_mode: "historical_replay",
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/forecasts",
      expect.objectContaining({ method: "POST" })
    );

    await client.getForecast("run/123");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/forecasts/run%2F123",
      expect.any(Object)
    );

    await client.getForecastPeaks("run-1", 40000);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/forecasts/run-1/peaks?capacity_kw=40000",
      expect.any(Object)
    );

    await client.listDevices({ dataset_id: "ds_1", enabled: true });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/devices?dataset_id=ds_1&enabled=true&limit=200&offset=0",
      expect.any(Object)
    );

    await client.createDevice({
      device_id: "dev_1",
      device_type: "ev_charger",
      rated_power_kw: 100,
      required_duration_hours: 1,
      allowed_intervals: [0, 1],
      interruptible: true,
      is_overnight_window: false,
      original_schedule: Array.from({ length: 24 }, (_, i) => (i === 0 ? 1 : 0)),
      enabled: true,
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/devices",
      expect.objectContaining({ method: "POST" })
    );

    await client.updateDevice("dev_1", { enabled: false });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/devices/dev_1",
      expect.objectContaining({ method: "PATCH" })
    );

    await client.createOptimizationRun({
      forecast_run_id: "run-1",
      scenario_level: "medium",
      use_registered_devices: false,
      fleet_mode: "community_fleets",
    });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/optimization-runs",
      expect.objectContaining({ method: "POST" })
    );

    await client.getForecastingMetrics();
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/metrics/forecasting",
      expect.any(Object)
    );

    await client.getTestPredictions("7d");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/metrics/test-predictions?window=7d",
      expect.any(Object)
    );

    await client.getOptimizationMetrics();
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/metrics/optimization",
      expect.any(Object)
    );

    await client.getReport("tuning_comparison");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://127.0.0.1:8000/api/v1/reports/tuning_comparison",
      expect.any(Object)
    );

    mockJsonFetch(204, null);
    await expect(client.deleteDevice("dev_1")).resolves.toBeUndefined();
  });

  it("parses structured FastAPI ErrorResponse into ApiClientError and propagates network errors", async () => {
    mockJsonFetch(422, {
      request_id: "req-xyz",
      error_code: "VALIDATION_FAILED",
      message: "Device schedule violates allowed window.",
      details: { field: "original_schedule" },
    });

    const client = new GridSmartApiClient("http://127.0.0.1:8000");
    await expect(client.getForecast("bad")).rejects.toMatchObject({
      name: "ApiClientError",
      status: 422,
      code: "VALIDATION_FAILED",
      message: "Device schedule violates allowed window.",
      requestId: "req-xyz",
    });

    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(client.getReady()).rejects.toThrow(/Failed to fetch/);
    expect(new ApiClientError(500, "INTERNAL", "oops").status).toBe(500);
  });
});
