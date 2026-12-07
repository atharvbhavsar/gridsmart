import { useRef, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EmptyState, ErrorBanner, KpiCard, LoadingState } from "../components/StatePanel";
import { ProvenanceTag, SolverStatusBadge } from "../components/StatusBadge";
import { useAppState } from "../context/AppStateContext";
import type { ScenarioLevel } from "../types/api";
import { formatKw, formatKwh, formatShortHour } from "../utils/formatting";

export function OptimizationPage() {
  const { client, activeForecast, activeOptimization, setActiveOptimization } = useAppState();
  const [scenarioLevel, setScenarioLevel] = useState<ScenarioLevel>("medium");
  const [useRegistered, setUseRegistered] = useState(false);
  const [hardCapInput, setHardCapInput] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  if (!activeForecast) {
    return (
      <EmptyState
        title="No active forecast selected"
        description="Generate or select a 24-hour forecast on the Forecasting page before running MILP optimization."
      />
    );
  }

  const handleRunOptimization = async (e: React.FormEvent) => {
    e.preventDefault();
    let parsedCap: number | null = null;
    if (hardCapInput.trim()) {
      parsedCap = Number(hardCapInput.trim());
      if (!Number.isFinite(parsedCap) || parsedCap <= 0) {
        setError("Hard grid capacity limit must be a positive number in kW.");
        return;
      }
    }

    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setRunning(true);
    setError(null);
    try {
      const res = await client.createOptimizationRun(
        {
          forecast_run_id: activeForecast.run_id,
          scenario_level: scenarioLevel,
          use_registered_devices: useRegistered,
          hard_capacity_kw: parsedCap,
        },
        ctrl.signal
      );
      if (!ctrl.signal.aborted) {
        setActiveOptimization(res);
      }
    } catch (err) {
      if (!ctrl.signal.aborted) {
        setError(err instanceof Error ? err.message : "MILP optimization failed");
      }
    } finally {
      if (!ctrl.signal.aborted) {
        setRunning(false);
      }
    }
  };

  const chartData = activeOptimization
    ? activeOptimization.timestamps.map((ts, idx) => ({
        hour: formatShortHour(ts),
        background_kw: Number((activeOptimization.background_demand_kw[idx] ?? 0).toFixed(2)),
        original_kw: Number((activeOptimization.original_total_kw[idx] ?? 0).toFixed(2)),
        optimized_kw:
          activeOptimization.optimized_total_kw.length === 24
            ? Number((activeOptimization.optimized_total_kw[idx] ?? 0).toFixed(2))
            : null,
      }))
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xl font-bold text-slate-900">MILP Peak Load Optimization</h2>
          <p className="text-sm text-slate-600">
            Minimize 24-hour peak electricity demand with PuLP + HiGHS while satisfying all device
            energy, window, deadline, and continuity constraints.
          </p>
        </div>
        <ProvenanceTag kind="optimized" />
      </div>

      <form
        onSubmit={handleRunOptimization}
        className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
      >
        <div className="grid gap-4 md:grid-cols-4 md:items-end">
          <div>
            <label
              htmlFor="opt-scenario-select"
              className="block text-xs font-semibold text-slate-700"
            >
              Flexibility Scenario Preset
            </label>
            <select
              id="opt-scenario-select"
              value={scenarioLevel}
              disabled={useRegistered}
              onChange={(e) => setScenarioLevel(e.target.value as ScenarioLevel)}
              className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-100"
            >
              <option value="low">Low Flexibility (30 simulated devices)</option>
              <option value="medium">Medium Flexibility (60 simulated devices)</option>
              <option value="high">High Flexibility (100 simulated devices)</option>
            </select>
          </div>

          <div>
            <label htmlFor="opt-hardcap-input" className="block text-xs font-semibold text-slate-700">
              Hard Grid Capacity Limit (kW, optional)
            </label>
            <input
              id="opt-hardcap-input"
              type="number"
              step="any"
              min="1"
              value={hardCapInput}
              onChange={(e) => setHardCapInput(e.target.value)}
              placeholder="Unbounded"
              className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="flex items-center pb-2">
            <label className="inline-flex items-center gap-2 text-xs font-semibold text-slate-800">
              <input
                type="checkbox"
                checked={useRegistered}
                onChange={(e) => setUseRegistered(e.target.checked)}
              />
              Use Registered DB Devices
            </label>
          </div>

          <div>
            <button
              type="submit"
              disabled={running}
              className="w-full rounded-md bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
            >
              {running ? "Solving MILP..." : "Run MILP Optimization"}
            </button>
          </div>
        </div>
      </form>

      {error && <ErrorBanner title="Optimization request failed" message={error} />}
      {running && <LoadingState label="Solving MILP with HiGHS and running schedule validator..." />}

      {activeOptimization && !running && (
        <>
          {(!activeOptimization.is_valid_schedule ||
            activeOptimization.status === "infeasible" ||
            activeOptimization.status === "timeout" ||
            activeOptimization.status === "error") && (
            <div
              role="alert"
              className="rounded-lg border border-rose-400 bg-rose-50 p-4 text-sm text-rose-950"
            >
              <div className="flex items-center gap-2 font-semibold">
                <SolverStatusBadge status={activeOptimization.status} />
                <span>Optimization did not produce a valid feasible schedule</span>
              </div>
              <p className="mt-1 text-xs">{activeOptimization.diagnostics.message}</p>
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Solver Status"
              value={`${activeOptimization.diagnostics.solver_name} — ${activeOptimization.status.toUpperCase()}`}
              subtext={`Solve: ${activeOptimization.diagnostics.solve_time_seconds.toFixed(4)}s | Binary vars: ${activeOptimization.diagnostics.binary_variable_count}`}
              badge={<SolverStatusBadge status={activeOptimization.status} />}
            />
            <KpiCard
              label="Original vs Optimized Peak"
              value={
                activeOptimization.optimized_peak_kw != null
                  ? formatKw(activeOptimization.optimized_peak_kw)
                  : "Infeasible"
              }
              subtext={`Original: ${formatKw(activeOptimization.original_peak_kw)}`}
            />
            <KpiCard
              label="Peak Reduction"
              value={
                activeOptimization.peak_reduction_kw != null
                  ? `${formatKw(activeOptimization.peak_reduction_kw)} (${(activeOptimization.peak_reduction_pct ?? 0).toFixed(2)}%)`
                  : "N/A"
              }
              subtext={`Validated: ${activeOptimization.is_valid_schedule ? "Passed" : "Not valid"}`}
            />
            <KpiCard
              label="Energy Conservation"
              value={activeOptimization.flexible_energy_preserved ? "PRESERVED (100%)" : "NOT PRESERVED"}
              subtext={
                activeOptimization.optimized_total_kwh != null
                  ? `Orig: ${formatKwh(activeOptimization.original_total_kwh)} | Opt: ${formatKwh(activeOptimization.optimized_total_kwh)}`
                  : `Orig total: ${formatKwh(activeOptimization.original_total_kwh)}`
              }
            />
          </div>

          {activeOptimization.is_valid_schedule && (
            <>
              <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
                <h3 className="mb-3 text-sm font-semibold text-slate-900">
                  Original vs MILP-Optimized 24h Electricity Demand
                </h3>
                <div className="h-80 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData} margin={{ top: 8, right: 16, left: 16, bottom: 8 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="hour" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} unit=" kW" width={92} />
                      <Tooltip />
                      <Legend />
                      <Line
                        type="monotone"
                        dataKey="background_kw"
                        name="Forecasted Background B[t] (kW)"
                        stroke="#64748b"
                        strokeDasharray="4 4"
                        dot={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="original_kw"
                        name="Original Total Demand (kW)"
                        stroke="#dc2626"
                        strokeWidth={2}
                      />
                      <Line
                        type="monotone"
                        dataKey="optimized_kw"
                        name="MILP Optimized Demand (kW)"
                        stroke="#059669"
                        strokeWidth={2.5}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
                <h3 className="mb-3 text-sm font-semibold text-slate-900">
                  Device Schedule Shifts ({activeOptimization.device_comparisons.length} devices)
                </h3>
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-left font-semibold text-slate-700">
                    <tr>
                      <th className="px-2.5 py-2">Device ID</th>
                      <th className="px-2.5 py-2">Type</th>
                      <th className="px-2.5 py-2">Power (kW)</th>
                      <th className="px-2.5 py-2">Orig Start</th>
                      <th className="px-2.5 py-2">Opt Start</th>
                      <th className="px-2.5 py-2">Shift</th>
                      <th className="px-2.5 py-2">Required vs Delivered</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {activeOptimization.device_comparisons.slice(0, 30).map((d) => (
                      <tr key={d.device_id}>
                        <td className="px-2.5 py-1.5 font-mono">{d.device_id}</td>
                        <td className="px-2.5 py-1.5">{d.device_type}</td>
                        <td className="px-2.5 py-1.5">{formatKw(d.rated_power_kw)}</td>
                        <td className="px-2.5 py-1.5">
                          {d.original_start_step != null ? `h${d.original_start_step}` : "Disabled"}
                        </td>
                        <td className="px-2.5 py-1.5">
                          {d.optimized_start_step != null ? `h${d.optimized_start_step}` : "Disabled"}
                        </td>
                        <td className="px-2.5 py-1.5">
                          {d.start_shift_hours === 0
                            ? "0h"
                            : d.start_shift_hours > 0
                              ? `+${d.start_shift_hours}h`
                              : `${d.start_shift_hours}h`}
                        </td>
                        <td className="px-2.5 py-1.5">
                          {formatKwh(d.enabled ? d.required_energy_kwh : 0)} /{" "}
                          {formatKwh(d.delivered_energy_kwh)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
