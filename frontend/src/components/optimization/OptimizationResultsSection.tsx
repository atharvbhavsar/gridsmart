import { AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import type { OptimizationResult } from "../../types/api";
import { formatMw, formatMwh } from "../../utils/formatting";
import { computePeakReductionPct } from "./optimizationUtils";

export function OptimizationResultsSection({ result }: { result: OptimizationResult }) {
  const isFailure =
    result.status === "infeasible" ||
    result.status === "unbounded" ||
    result.status === "error" ||
    !result.is_valid_schedule ||
    result.optimized_peak_kw === null;

  const isOptimal = result.status === "optimal" && result.is_valid_schedule;
  const isFeasibleOnly = result.status === "feasible" || result.status === "timeout";

  if (isFailure) {
    return (
      <section
        aria-label="Optimization Results"
        className="rounded-xl border border-rose-300 bg-rose-50 p-5 shadow-sm"
      >
        <div className="flex items-start gap-3">
          <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-700" aria-hidden="true" />
          <div className="space-y-1">
            <h2 className="text-lg font-bold text-rose-950">
              2. Optimization Failed ({result.status.toUpperCase()})
            </h2>
            <p className="text-sm text-rose-900">
              {result.diagnostics.message ||
                "The optimizer could not find a valid schedule satisfying all constraints."}
            </p>
            <p className="text-xs text-rose-800">
              Original Peak: <strong>{formatMw(result.original_peak_kw)}</strong> · Constraint
              Validation:{" "}
              <strong>{result.is_valid_schedule ? "Passed" : "Failed / Not Valid"}</strong>
            </p>
          </div>
        </div>
      </section>
    );
  }

  const optPeakKw = result.optimized_peak_kw!;
  const absReductionKw = Math.max(0, result.original_peak_kw - optPeakKw);
  const pctReduction = computePeakReductionPct(result.original_peak_kw, optPeakKw);

  const statusLabel = isOptimal
    ? "Optimal (Proven Global Minimum)"
    : isFeasibleOnly
    ? "Feasible (Not Proven Optimal)"
    : result.status.toUpperCase();

  return (
    <section
      aria-label="Optimization Results"
      className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold text-slate-900">2. Optimization Results</h2>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
            isOptimal
              ? "border-emerald-300 bg-emerald-50 text-emerald-900"
              : "border-amber-300 bg-amber-50 text-amber-900"
          }`}
        >
          {isOptimal ? (
            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          {statusLabel}
        </span>
      </div>

      {/* 4 Prominent KPI Cards */}
      <div aria-label="Optimization KPIs" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Original Peak Demand
          </p>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {formatMw(result.original_peak_kw)}
          </p>
          <p className="mt-1 text-xs text-slate-600">Before rescheduling flexible loads</p>
        </div>

        <div
          className={`rounded-xl border p-4 ${
            isOptimal
              ? "border-emerald-200 bg-emerald-50/60"
              : "border-amber-200 bg-amber-50/60"
          }`}
        >
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
            Optimized Peak Demand
          </p>
          <p
            className={`mt-2 text-2xl font-bold ${
              isOptimal ? "text-emerald-900" : "text-amber-900"
            }`}
          >
            {formatMw(optPeakKw)}
          </p>
          <p className="mt-1 text-xs text-slate-700">After MILP peak-shaving</p>
        </div>

        <div
          className={`rounded-xl border p-4 ${
            isOptimal
              ? "border-emerald-200 bg-emerald-50/60"
              : "border-amber-200 bg-amber-50/60"
          }`}
        >
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
            Peak Reduction (%)
          </p>
          <p
            className={`mt-2 text-2xl font-bold ${
              isOptimal ? "text-emerald-800" : "text-amber-900"
            }`}
          >
            {pctReduction !== null ? `${pctReduction.toFixed(2)}%` : "N/A"}
          </p>
          <p className="mt-1 text-xs text-slate-700">(Original - Optimized) / Original</p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Absolute Peak Reduction
          </p>
          <p className="mt-2 text-2xl font-bold text-slate-900">{formatMw(absReductionKw)}</p>
          <p className="mt-1 text-xs text-slate-600">Demand shaved at peak hour</p>
        </div>
      </div>

      {/* 5 Verification Metrics below KPI cards */}
      <div className="grid gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs sm:grid-cols-2 lg:grid-cols-5">
        <div>
          <span className="block text-slate-500">Energy Requirements</span>
          <span
            className={`mt-0.5 inline-flex items-center gap-1 font-bold ${
              result.flexible_energy_preserved ? "text-emerald-800" : "text-rose-700"
            }`}
          >
            {result.flexible_energy_preserved ? "100% Fulfilled" : "Energy Mismatch"}
          </span>
        </div>

        <div>
          <span className="block text-slate-500">Energy Before Optimization</span>
          <span className="mt-0.5 block font-bold text-slate-900">
            {formatMwh(result.original_total_kwh)}
          </span>
        </div>

        <div>
          <span className="block text-slate-500">Energy After Optimization</span>
          <span className="mt-0.5 block font-bold text-slate-900">
            {formatMwh(result.optimized_total_kwh)}
          </span>
        </div>

        <div>
          <span className="block text-slate-500">Constraint Violations</span>
          <span
            className={`mt-0.5 block font-bold ${
              result.is_valid_schedule ? "text-emerald-800" : "text-rose-700"
            }`}
          >
            {result.is_valid_schedule ? "0 Violations" : "Violations Detected"}
          </span>
        </div>

        <div>
          <span className="block text-slate-500">Optimization Status</span>
          <span
            className={`mt-0.5 block font-bold ${
              isOptimal ? "text-emerald-800" : "text-amber-800"
            }`}
          >
            {statusLabel}
          </span>
        </div>
      </div>
    </section>
  );
}
