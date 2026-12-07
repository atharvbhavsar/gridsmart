import { Calendar, ChevronDown, Play, Plus, Sliders, Trash2 } from "lucide-react";
import { ErrorBanner, LoadingState } from "../StatePanel";
import type {
  DeviceResponse,
  DeviceType,
  ForecastResponse,
  ScenarioLevel,
} from "../../types/api";
import { formatKw, formatMw } from "../../utils/formatting";

export interface OptimizationControlsCardProps {
  activeForecast: ForecastResponse | null;
  scenarioLevel: ScenarioLevel;
  onSelectScenarioLevel: (level: ScenarioLevel) => void;
  useCustomShare: boolean;
  onToggleCustomShare: (checked: boolean) => void;
  customSharePct: string;
  onChangeCustomSharePct: (value: string) => void;
  useReferenceSmallSim: boolean;
  onToggleReferenceSmallSim: (checked: boolean) => void;
  useCustomDevices: boolean;
  onToggleCustomDevices: (checked: boolean) => void;
  hardCapacityKw: string;
  onChangeHardCapacityKw: (value: string) => void;
  running: boolean;
  hasDataset: boolean;
  onGenerateDefaultForecast: () => void;
  onNavigateToForecasting: () => void;
  onRunOptimization: () => void;
  // Custom device builder props (inside Advanced Settings)
  devices: DeviceResponse[];
  devicesLoading: boolean;
  presentationMode?: boolean;
  deviceError: string | null;
  formValidationError: string | null;
  newDeviceId: string;
  onChangeNewDeviceId: (val: string) => void;
  newDeviceType: DeviceType;
  onChangeNewDeviceType: (val: DeviceType) => void;
  newRatedKw: string;
  onChangeNewRatedKw: (val: string) => void;
  newDurationHrs: string;
  onChangeNewDurationHrs: (val: string) => void;
  newAllowedStart: string;
  onChangeNewAllowedStart: (val: string) => void;
  newAllowedEnd: string;
  onChangeNewAllowedEnd: (val: string) => void;
  newOrigStart: string;
  onChangeNewOrigStart: (val: string) => void;
  newInterruptible: boolean;
  onChangeNewInterruptible: (val: boolean) => void;
  onCreateCustomDevice: (e: React.FormEvent) => void;
  onToggleDeviceEnabled: (device: DeviceResponse) => void;
  onDeleteDevice: (deviceId: string) => void;
}

const SCENARIO_OPTIONS: { level: ScenarioLevel; label: string; share: string; hint: string }[] = [
  { level: "low", label: "Low", share: "5%", hint: "Small flexible fleet (~5% of peak)" },
  { level: "medium", label: "Medium", share: "10%", hint: "Balanced fleet (~10% of peak)" },
  { level: "high", label: "High", share: "18%", hint: "Large flexible fleet (~18% of peak)" },
];

export function OptimizationControlsCard(props: OptimizationControlsCardProps) {
  const {
    activeForecast,
    scenarioLevel,
    onSelectScenarioLevel,
    useCustomShare,
    onToggleCustomShare,
    customSharePct,
    onChangeCustomSharePct,
    useReferenceSmallSim,
    onToggleReferenceSmallSim,
    useCustomDevices,
    onToggleCustomDevices,
    hardCapacityKw,
    onChangeHardCapacityKw,
    running,
    hasDataset,
    onGenerateDefaultForecast,
    onNavigateToForecasting,
    onRunOptimization,
    devices,
    devicesLoading,
    presentationMode = false,
    deviceError,
    formValidationError,
    newDeviceId,
    onChangeNewDeviceId,
    newDeviceType,
    onChangeNewDeviceType,
    newRatedKw,
    onChangeNewRatedKw,
    newDurationHrs,
    onChangeNewDurationHrs,
    newAllowedStart,
    onChangeNewAllowedStart,
    newAllowedEnd,
    onChangeNewAllowedEnd,
    newOrigStart,
    onChangeNewOrigStart,
    newInterruptible,
    onChangeNewInterruptible,
    onCreateCustomDevice,
    onToggleDeviceEnabled,
    onDeleteDevice,
  } = props;

  const canOptimize =
    Boolean(activeForecast) &&
    !running &&
    (!useCustomDevices || devices.some((d) => d.enabled));

  return (
    <section
      aria-label="Optimization Controls"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-[18px] font-semibold text-[#0F172A] sm:text-[20px]">
            1. Optimization Controls
          </h2>
          <p className="mt-1 text-[13px] text-[#64748B]">
            Choose how much flexible electricity usage can shift to off-peak hours, then run the
            optimizer on your active 24-hour forecast.
          </p>
        </div>

        {activeForecast ? (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-sky-200 bg-sky-50 px-3.5 py-2 text-xs text-sky-950">
            <span className="inline-flex items-center gap-1.5">
              <Calendar className="h-3.5 w-3.5 text-sky-700" aria-hidden="true" />
              <strong>Forecast Date:</strong> {activeForecast.forecast_origin.slice(0, 10)}
            </span>
            <span>
              <strong>Predicted Peak:</strong> {formatMw(activeForecast.summary_peak_kw)}
            </span>
            <button
              type="button"
              onClick={onNavigateToForecasting}
              className="font-semibold text-sky-800 underline hover:text-sky-600"
            >
              Change Date
            </button>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs text-amber-950">
            <span>No active 24-hour forecast loaded.</span>
            <button
              type="button"
              disabled={running || !hasDataset}
              onClick={onGenerateDefaultForecast}
              className="rounded-md bg-sky-700 px-3 py-1 font-semibold text-white hover:bg-sky-800 disabled:opacity-50"
            >
              Generate Peak-Day Forecast
            </button>
            <button
              type="button"
              onClick={onNavigateToForecasting}
              className="font-semibold underline hover:text-amber-800"
            >
              Open Forecasting
            </button>
          </div>
        )}
      </div>

      {/* Simple Low / Medium / High Selector + Prominent CTA */}
      <div className="mt-5 flex flex-col gap-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="space-y-2">
          <p className="text-xs font-bold uppercase tracking-wide text-slate-700">
            Flexible Electricity Usage
          </p>
          <div className="grid gap-2.5 sm:grid-cols-3">
            {SCENARIO_OPTIONS.map((opt) => {
              const selected =
                !useCustomShare &&
                !useReferenceSmallSim &&
                !useCustomDevices &&
                scenarioLevel === opt.level;
              return (
                <button
                  key={opt.level}
                  type="button"
                  onClick={() => {
                    onToggleCustomShare(false);
                    onToggleReferenceSmallSim(false);
                    onToggleCustomDevices(false);
                    onSelectScenarioLevel(opt.level);
                  }}
                  aria-pressed={selected}
                  className={`rounded-lg border px-4 py-2.5 text-left transition-colors ${
                    selected
                      ? "border-[#1D4ED8] bg-[#1D4ED8] text-white"
                      : "border-[#E2E8F0] bg-white text-[#0F172A] hover:bg-[#F8FAFC]"
                  }`}
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="text-sm font-bold">{opt.label}</span>
                    <span
                      className={`text-xs font-semibold ${
                        selected ? "text-[#EFF6FF]" : "text-[#1D4ED8]"
                      }`}
                    >
                      {opt.share}
                    </span>
                  </div>
                  <p
                    className={`mt-0.5 text-[11px] ${
                      selected ? "text-[#EFF6FF]" : "text-[#64748B]"
                    }`}
                  >
                    {opt.hint}
                  </p>
                </button>
              );
            })}
          </div>
          <p className="text-xs text-slate-600">
            These percentages represent <strong>simulated flexible load share</strong> (total
            flexible rated power relative to predicted background peak demand),{" "}
            <strong>not</strong> a guaranteed peak reduction percentage.
          </p>
        </div>

        <div className="shrink-0">
          <button
            type="button"
            disabled={!canOptimize}
            onClick={onRunOptimization}
            className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[#1D4ED8] px-6 py-3 text-[14px] font-semibold text-white transition-colors hover:bg-[#1E40AF] focus:outline-none focus:ring-2 focus:ring-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50 lg:w-auto"
          >
            <Play className="h-4 w-4" aria-hidden="true" />
            {running ? "Optimizing Schedule..." : "Optimize Peak Demand"}
          </button>
        </div>
      </div>

      {/* Collapsed Advanced Settings (hidden in Presentation Mode) */}
      {!presentationMode && (
      <details className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-xs text-slate-700">
        <summary className="flex cursor-pointer items-center gap-1.5 font-semibold text-slate-800">
          <Sliders className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Advanced Settings</span>
          <ChevronDown className="ml-auto h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
        </summary>

        <div className="mt-3 space-y-4 border-t border-slate-200 pt-3">
          <div className="grid gap-3 md:grid-cols-3">
            {/* Custom flexibility % */}
            <div className="rounded-lg border border-slate-200 bg-white p-3">
              <label className="flex items-center gap-2 font-semibold text-slate-800">
                <input
                  type="checkbox"
                  checked={useCustomShare}
                  onChange={(e) => {
                    onToggleCustomShare(e.target.checked);
                    if (e.target.checked) {
                      onToggleReferenceSmallSim(false);
                      onToggleCustomDevices(false);
                    }
                  }}
                />
                Custom Flexible Share (%)
              </label>
              <div className="mt-2 flex items-center gap-2">
                <input
                  type="number"
                  min={1}
                  max={50}
                  step={0.5}
                  disabled={!useCustomShare}
                  value={customSharePct}
                  onChange={(e) => onChangeCustomSharePct(e.target.value)}
                  aria-label="Custom flexible share percentage"
                  className="w-24 rounded border border-slate-300 px-2 py-1 text-xs disabled:bg-slate-100"
                />
                <span className="text-slate-500">% of background peak</span>
              </div>
            </div>

            {/* 60-Device Small Simulation */}
            <div className="rounded-lg border border-slate-200 bg-white p-3">
              <label className="flex items-center gap-2 font-semibold text-slate-800">
                <input
                  type="checkbox"
                  checked={useReferenceSmallSim}
                  onChange={(e) => {
                    onToggleReferenceSmallSim(e.target.checked);
                    if (e.target.checked) {
                      onToggleCustomShare(false);
                      onToggleCustomDevices(false);
                    }
                  }}
                />
                60-Device Small Simulation
              </label>
              <p className="mt-1.5 text-[11px] text-slate-500">
                Uses 60 individual residential appliances (~112 kW total) instead of community-scale
                aggregated fleets.
              </p>
            </div>

            {/* Hard Grid Capacity Limit */}
            <div className="rounded-lg border border-slate-200 bg-white p-3">
              <label htmlFor="hard-cap-input" className="block font-semibold text-slate-800">
                Grid Capacity Limit (kW, optional)
              </label>
              <input
                id="hard-cap-input"
                type="number"
                min={1}
                step={100}
                value={hardCapacityKw}
                onChange={(e) => onChangeHardCapacityKw(e.target.value)}
                placeholder="e.g. 340000"
                className="mt-2 w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
            </div>
          </div>

          {/* Custom Device / Fleet Builder */}
          <div className="rounded-lg border border-slate-200 bg-white p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="flex items-center gap-2 font-semibold text-slate-800">
                <input
                  type="checkbox"
                  checked={useCustomDevices}
                  onChange={(e) => {
                    onToggleCustomDevices(e.target.checked);
                    if (e.target.checked) {
                      onToggleCustomShare(false);
                      onToggleReferenceSmallSim(false);
                    }
                  }}
                />
                Use Custom Device / Fleet Builder ({devices.filter((d) => d.enabled).length} enabled
                / {devices.length} registered)
              </label>
            </div>

            <form
              onSubmit={onCreateCustomDevice}
              className="mt-3 grid gap-2 sm:grid-cols-4 lg:grid-cols-8"
            >
              <input
                type="text"
                value={newDeviceId}
                onChange={(e) => onChangeNewDeviceId(e.target.value)}
                placeholder="Device ID"
                aria-label="Device ID"
                className="rounded border border-slate-300 px-2 py-1.5 text-xs sm:col-span-2"
              />
              <select
                value={newDeviceType}
                onChange={(e) => onChangeNewDeviceType(e.target.value as DeviceType)}
                aria-label="Device type"
                className="rounded border border-slate-300 px-2 py-1.5 text-xs"
              >
                <option value="ev_charger">EV Charger</option>
                <option value="washing_machine">Washing Machine</option>
                <option value="water_heater">Water Heater</option>
                <option value="water_pump">Water Pump</option>
              </select>
              <input
                type="number"
                min={0.1}
                step={0.1}
                value={newRatedKw}
                onChange={(e) => onChangeNewRatedKw(e.target.value)}
                placeholder="Power kW"
                aria-label="Rated power kW"
                className="rounded border border-slate-300 px-2 py-1.5 text-xs"
              />
              <input
                type="number"
                min={1}
                max={24}
                value={newDurationHrs}
                onChange={(e) => onChangeNewDurationHrs(e.target.value)}
                placeholder="Hours"
                aria-label="Required duration hours"
                className="rounded border border-slate-300 px-2 py-1.5 text-xs"
              />
              <input
                type="number"
                min={0}
                max={23}
                value={newOrigStart}
                onChange={(e) => onChangeNewOrigStart(e.target.value)}
                placeholder="Orig Start"
                aria-label="Original start hour"
                className="rounded border border-slate-300 px-2 py-1.5 text-xs"
              />
              <div className="flex items-center gap-1">
                <input
                  type="number"
                  min={0}
                  max={23}
                  value={newAllowedStart}
                  onChange={(e) => onChangeNewAllowedStart(e.target.value)}
                  aria-label="Allowed window start"
                  className="w-12 rounded border border-slate-300 px-1.5 py-1.5 text-xs"
                />
                <span>–</span>
                <input
                  type="number"
                  min={0}
                  max={23}
                  value={newAllowedEnd}
                  onChange={(e) => onChangeNewAllowedEnd(e.target.value)}
                  aria-label="Allowed window end"
                  className="w-12 rounded border border-slate-300 px-1.5 py-1.5 text-xs"
                />
              </div>
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-1 rounded bg-sky-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-800"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                Add
              </button>
            </form>

            <label className="mt-2 inline-flex items-center gap-1.5 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={newInterruptible}
                onChange={(e) => onChangeNewInterruptible(e.target.checked)}
              />
              Allow splitting runtime across non-consecutive hours (interruptible)
            </label>

            {formValidationError && (
              <div className="mt-2">
                <ErrorBanner title="Invalid device parameters" message={formValidationError} />
              </div>
            )}
            {deviceError && (
              <div className="mt-2">
                <ErrorBanner title="Device error" message={deviceError} />
              </div>
            )}

            {devicesLoading ? (
              <div className="mt-2">
                <LoadingState label="Loading registered devices..." />
              </div>
            ) : (
              devices.length > 0 && (
                <div className="mt-3 max-h-44 overflow-y-auto rounded border border-slate-200">
                  <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                    <thead className="bg-slate-50 text-slate-600">
                      <tr>
                        <th className="px-2.5 py-1.5">Device</th>
                        <th className="px-2.5 py-1.5">Power</th>
                        <th className="px-2.5 py-1.5">Duration</th>
                        <th className="px-2.5 py-1.5">Status</th>
                        <th className="px-2.5 py-1.5 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {devices.map((d) => (
                        <tr key={d.device_id}>
                          <td className="px-2.5 py-1.5 font-medium">{d.device_id}</td>
                          <td className="px-2.5 py-1.5 font-mono">
                            {formatKw(d.rated_power_kw, 1)}
                          </td>
                          <td className="px-2.5 py-1.5">{d.required_duration_hours}h</td>
                          <td className="px-2.5 py-1.5">
                            <button
                              type="button"
                              onClick={() => onToggleDeviceEnabled(d)}
                              className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                                d.enabled
                                  ? "bg-emerald-100 text-emerald-800"
                                  : "bg-slate-200 text-slate-600"
                              }`}
                            >
                              {d.enabled ? "Enabled" : "Disabled"}
                            </button>
                          </td>
                          <td className="px-2.5 py-1.5 text-right">
                            <button
                              type="button"
                              aria-label={`Delete ${d.device_id}`}
                              onClick={() => onDeleteDevice(d.device_id)}
                              className="text-rose-600 hover:text-rose-800"
                            >
                              <Trash2 className="inline h-3.5 w-3.5" />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            )}
          </div>

          <p className="text-[11px] text-slate-500">
            <strong>Solver configuration:</strong> PuLP + HiGHS MILP, discrete 1-hour intervals,
            minimizes maximum hourly total demand (Pmax) with non-interruptible
            binary start variables and independent post-solve constraint verification.
          </p>
        </div>
      </details>
      )}
    </section>
  );
}
