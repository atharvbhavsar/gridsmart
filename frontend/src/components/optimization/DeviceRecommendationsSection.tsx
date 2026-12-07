import { useMemo, useState } from "react";
import { CheckCircle2, ChevronDown, Download, XCircle } from "lucide-react";
import type { OptimizationResult } from "../../types/api";
import { downloadCsv, formatMwh, formatSmartEnergy, formatSmartPower } from "../../utils/formatting";
import { DeviceLogo } from "./DeviceLogo";
import {
  CATEGORY_LABELS,
  computeShiftedEnergyKwh,
  formatOperatingWindow,
  groupDevicesByCategory,
  humanReadableDeviceName,
  toCategoryKey,
  type DeviceCategoryKey,
} from "./optimizationUtils";

const HOURS = Array.from({ length: 24 }, (_, h) => h);

export function DeviceRecommendationsSection({ result }: { result: OptimizationResult }) {
  const [selectedCategory, setSelectedCategory] = useState<"all" | DeviceCategoryKey>("all");

  const categorySummaries = useMemo(
    () => groupDevicesByCategory(result.device_comparisons),
    [result.device_comparisons]
  );

  const filteredDevices = useMemo(() => {
    if (selectedCategory === "all") return result.device_comparisons;
    return result.device_comparisons.filter(
      (d) => toCategoryKey(d.device_type) === selectedCategory
    );
  }, [result.device_comparisons, selectedCategory]);

  const totalShiftedEnergyKwh = useMemo(() => computeShiftedEnergyKwh(result), [result]);

  const handleDownloadScheduleCsv = () => {
    downloadCsv(
      `gridsmart_schedule_${result.optimization_id.slice(0, 8)}.csv`,
      [
        "device_name",
        "device_id",
        "category",
        "enabled",
        "interruptible",
        "rated_power_kw",
        "required_energy_kwh",
        "delivered_energy_kwh",
        "original_window",
        "recommended_window",
        "shift_hours",
      ],
      result.device_comparisons.map((d) => [
        humanReadableDeviceName(d.device_id, d.device_type),
        d.device_id,
        CATEGORY_LABELS[toCategoryKey(d.device_type)],
        d.enabled,
        d.interruptible,
        d.rated_power_kw.toFixed(1),
        d.required_energy_kwh.toFixed(1),
        d.delivered_energy_kwh.toFixed(1),
        formatOperatingWindow(d.original_schedule, d.interruptible),
        formatOperatingWindow(d.optimized_schedule, d.interruptible),
        d.start_shift_hours,
      ])
    );
  };

  return (
    <section
      aria-label="Optimized Device Recommendations"
      className="space-y-5 rounded-[10px] border border-[#E2E8F0] bg-white p-5 sm:p-6"
    >
      <div>
        <h2 className="text-[18px] font-semibold text-[#0F172A] sm:text-[20px]">
          4. Optimized Device Recommendations
        </h2>
        <p className="mt-1 text-[13px] text-[#64748B]">
          Recommended operating windows grouped by appliance category. Rescheduled groups appear
          first; unchanged groups keep their original hours.
        </p>
      </div>

      {/* Grouped Category Cards */}
      <div className="grid gap-5 lg:grid-cols-2">
        {categorySummaries.map((cat) => (
          <div
            key={cat.category}
            className="flex flex-col rounded-[10px] border border-[#E2E8F0] bg-white p-5"
          >
            {/* Card Header with Device Logo */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3.5">
              <div className="flex items-center gap-3">
                <DeviceLogo category={cat.category} size="md" />
                <div>
                  <h3 className="text-[15px] font-semibold text-[#0F172A]">{cat.label}</h3>
                  <p className="text-[12px] text-[#64748B]">
                    {cat.totalUnits.toLocaleString()}{" "}
                    {cat.totalUnits === 1 ? "unit" : "units"} across {cat.deviceCount}{" "}
                    {cat.deviceCount === 1 ? "schedule group" : "fleet blocks"}
                  </p>
                </div>
              </div>

              <span
                className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[11px] font-medium ${
                  cat.constraintsSatisfied
                    ? "border-[#A7F3D0] bg-[#ECFDF5] text-[#059669]"
                    : "border-[#FECACA] bg-[#FEF2F2] text-[#DC2626]"
                }`}
              >
                {cat.constraintsSatisfied ? (
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                ) : (
                  <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                {cat.constraintsSatisfied ? "All Constraints Satisfied" : "Constraint Issue"}
              </span>
            </div>

            {/* Clean 3-column KPI strip */}
            <div className="grid grid-cols-3 gap-3 border-b border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5 text-[12px]">
              <div>
                <span className="block text-[11px] text-[#64748B]">Total Power</span>
                <strong className="font-semibold text-[#0F172A]">
                  {formatSmartPower(cat.totalRatedKw)}
                </strong>
              </div>
              <div>
                <span className="block text-[11px] text-[#64748B]">Energy Delivered</span>
                <strong className="font-semibold text-[#0F172A]">
                  {formatSmartEnergy(cat.deliveredEnergyKwh)}
                </strong>
              </div>
              <div>
                <span className="block text-[11px] text-[#64748B]">Actions</span>
                <strong className="font-semibold text-[#0F172A]">
                  {cat.rescheduledCount} moved · {cat.unchangedCount} same
                </strong>
              </div>
            </div>

            {/* Clean Structured Schedule Table */}
            <div className="mt-3 overflow-x-auto">
              <table className="min-w-full divide-y divide-[#E2E8F0] text-left text-[12px] tabular-nums">
                <thead className="text-[11px] font-medium text-[#64748B]">
                  <tr>
                    <th className="py-2 pr-3">Fleet / Units</th>
                    <th className="py-2 pr-3">Original</th>
                    <th className="py-2 pr-3">Recommended</th>
                    <th className="py-2 text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0] text-[#334155]">
                  {cat.scheduleSubgroups.map((sg, idx) => (
                    <tr key={idx}>
                      <td className="whitespace-nowrap py-2 pr-3 font-medium text-[#0F172A]">
                        {sg.unitCount.toLocaleString()}{" "}
                        {sg.unitCount === 1 ? "unit" : "units"}
                      </td>
                      <td className="py-2 pr-3 text-[#64748B]">{sg.originalWindow}</td>
                      <td
                        className={`py-2 pr-3 font-medium ${
                          sg.changed ? "text-[#059669]" : "text-[#64748B]"
                        }`}
                      >
                        {sg.changed ? sg.optimizedWindow : "No change required"}
                      </td>
                      <td className="whitespace-nowrap py-2 text-right">
                        <span
                          className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-medium ${
                            sg.changed
                              ? "bg-[#ECFDF5] text-[#059669]"
                              : "bg-[#F8FAFC] text-[#64748B]"
                          }`}
                        >
                          {sg.changed ? "Shifted" : "Unchanged"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ))}
      </div>

      {/* Collapsible Detailed Device Schedule */}
      <details className="rounded-[10px] border border-[#E2E8F0] bg-[#F8FAFC] p-4">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-[14px] font-semibold text-[#0F172A]">
          <span>View Detailed Device Schedule</span>
          <ChevronDown className="h-4 w-4 text-[#64748B]" aria-hidden="true" />
        </summary>

        <div className="mt-4 space-y-4 border-t border-[#E2E8F0] pt-4">
          {/* Controls, Legend, and CSV Download */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3 text-[12px]">
              <label className="font-semibold text-[#334155]">
                Filter by Category:{" "}
                <select
                  value={selectedCategory}
                  onChange={(e) =>
                    setSelectedCategory(e.target.value as "all" | DeviceCategoryKey)
                  }
                  className="ml-1 rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1 text-[12px] font-medium text-[#0F172A]"
                >
                  <option value="all">All Categories ({result.device_comparisons.length})</option>
                  {categorySummaries.map((cat) => (
                    <option key={cat.category} value={cat.category}>
                      {cat.label} ({cat.deviceCount})
                    </option>
                  ))}
                </select>
              </label>
              <span className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1 font-medium text-[#334155]">
                Shifted Energy: <strong>{formatMwh(totalShiftedEnergyKwh)}</strong>
              </span>
            </div>

            <button
              type="button"
              onClick={handleDownloadScheduleCsv}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-[12px] font-semibold text-[#334155] hover:bg-[#F8FAFC]"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Download Schedule CSV
            </button>
          </div>

          {/* Color Legend */}
          <div className="flex flex-wrap items-center gap-4 text-[12px] text-[#334155]">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-sm bg-[#D97706]" aria-hidden="true" />
              Original Only
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-sm bg-[#059669]" aria-hidden="true" />
              Optimized Only
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-sm bg-[#1D4ED8]" aria-hidden="true" />
              Overlapping (Unchanged)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-sm bg-[#E2E8F0]" aria-hidden="true" />
              Inactive
            </span>
          </div>

          {/* 24-Hour Timeline with 00:00 - 23:00 Header */}
          <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white p-3">
            <div className="min-w-[780px] space-y-1.5">
              <div className="flex items-center gap-2 border-b border-[#E2E8F0] pb-1.5 text-[10px] font-semibold text-[#64748B]">
                <div className="w-52 shrink-0">Device</div>
                <div className="grid flex-1 grid-cols-24 gap-0.5 text-center">
                  {HOURS.map((h) => (
                    <div key={h}>{String(h).padStart(2, "0")}:00</div>
                  ))}
                </div>
              </div>

              {filteredDevices.map((dev) => {
                const displayName = humanReadableDeviceName(dev.device_id, dev.device_type);
                return (
                  <div key={dev.device_id} className="flex items-center gap-2 text-[12px]">
                    <div
                      className="w-52 shrink-0 truncate font-medium text-[#0F172A]"
                      title={dev.device_id}
                    >
                      {displayName}
                    </div>
                    <div className="grid flex-1 grid-cols-24 gap-0.5">
                      {HOURS.map((h) => {
                        const origOn = dev.original_schedule[h] === 1;
                        const optOn = dev.optimized_schedule[h] === 1;
                        let cls = "bg-[#E2E8F0]";
                        let stateLabel = "Inactive";
                        if (origOn && optOn) {
                          cls = "bg-[#1D4ED8]";
                          stateLabel = "Overlapping (Original & Optimized)";
                        } else if (!origOn && optOn) {
                          cls = "bg-[#059669]";
                          stateLabel = "Optimized Only";
                        } else if (origOn && !optOn) {
                          cls = "bg-[#D97706]";
                          stateLabel = "Original Only";
                        }
                        return (
                          <div
                            key={h}
                            title={`${displayName} · ${String(h).padStart(2, "0")}:00 — ${stateLabel}`}
                            className={`h-4 rounded-[2px] ${cls}`}
                          />
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Per-Device Table */}
          <div className="max-h-72 overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
            <table className="min-w-full divide-y divide-[#E2E8F0] text-left text-[12px] tabular-nums">
              <thead className="sticky top-0 bg-[#F8FAFC] text-[#64748B]">
                <tr>
                  <th className="px-3 py-2 font-medium">Device</th>
                  <th className="px-3 py-2 font-medium">Rated Power</th>
                  <th className="px-3 py-2 font-medium">Required / Delivered</th>
                  <th className="px-3 py-2 font-medium">Original Schedule</th>
                  <th className="px-3 py-2 font-medium">Recommended Schedule</th>
                  <th className="px-3 py-2 font-medium">Shift (hrs)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0] text-[#334155]">
                {filteredDevices.map((d) => (
                  <tr key={d.device_id}>
                    <td className="px-3 py-2 font-medium text-[#0F172A]">
                      <div>{humanReadableDeviceName(d.device_id, d.device_type)}</div>
                      <div className="font-mono text-[10px] text-[#64748B]">{d.device_id}</div>
                    </td>
                    <td className="px-3 py-2">{formatSmartPower(d.rated_power_kw)}</td>
                    <td className="px-3 py-2">
                      {formatSmartEnergy(d.required_energy_kwh)} /{" "}
                      {formatSmartEnergy(d.delivered_energy_kwh)}
                    </td>
                    <td className="px-3 py-2 text-[#64748B]">
                      {formatOperatingWindow(d.original_schedule, d.interruptible)}
                    </td>
                    <td className="px-3 py-2 font-medium text-[#059669]">
                      {formatOperatingWindow(d.optimized_schedule, d.interruptible)}
                    </td>
                    <td className="px-3 py-2">{d.start_shift_hours}h</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Expandable Technical Solver Details */}
          <details className="rounded-lg border border-[#E2E8F0] bg-white p-3 text-[12px] text-[#64748B]">
            <summary className="cursor-pointer font-semibold text-[#0F172A]">
              Technical Optimization &amp; Solver Diagnostics
            </summary>
            <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <strong>Optimization ID:</strong> {result.optimization_id}
              </div>
              <div>
                <strong>Solver:</strong> {result.diagnostics.solver_name} (
                {result.diagnostics.raw_lp_status_label})
              </div>
              <div>
                <strong>Binary Vars / Constraints:</strong>{" "}
                {result.diagnostics.binary_variable_count} / {result.diagnostics.constraint_count}
              </div>
              <div>
                <strong>Solve Time:</strong> {result.diagnostics.solve_time_seconds.toFixed(3)}s
              </div>
            </div>
            <p className="mt-2">{result.formulation_assumptions}</p>
          </details>
        </div>
      </details>
    </section>
  );
}
