import { formatKw, formatKwh, formatMw, formatMwh } from "../../utils/formatting";
import { DeviceLogo } from "./DeviceLogo";
import type { ShiftActionStep } from "./simulationEngine";

const HOURS = Array.from({ length: 24 }, (_, h) => h);

function formatPower(kw: number): string {
  return Math.abs(kw) >= 1000 ? formatMw(kw, 2) : formatKw(kw, 1);
}

function formatEnergy(kwh: number): string {
  return Math.abs(kwh) >= 1000 ? formatMwh(kwh, 2) : formatKwh(kwh, 1);
}

export function DeviceShiftTimeline({
  steps,
  completedSteps,
  activeStep,
  reducedMotion,
}: {
  steps: ShiftActionStep[];
  completedSteps: number;
  activeStep: ShiftActionStep | null;
  reducedMotion: boolean;
}) {
  return (
    <div className="space-y-4">
      {/* Live Action Explanation Card */}
      <div className="rounded-xl border border-sky-200 bg-sky-50/70 p-4">
        {activeStep ? (
          <div className="flex flex-wrap items-start gap-3">
            <DeviceLogo
              category={activeStep.category}
              active={activeStep.changed}
              size="lg"
            />
            <div className="min-w-0 flex-1 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-bold text-slate-900">
                  Step {activeStep.stepIndex}: {activeStep.categoryLabel} (
                  {activeStep.unitCount.toLocaleString()}{" "}
                  {activeStep.unitCount === 1 ? "unit" : "units"})
                </p>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                    activeStep.changed
                      ? "bg-emerald-100 text-emerald-900"
                      : "bg-slate-200 text-slate-700"
                  }`}
                >
                  {activeStep.changed
                    ? activeStep.interruptible
                      ? "Interruptible Interval Shift"
                      : "Continuous Block Shift"
                    : "No change required."}
                </span>
              </div>
              <p className="text-xs leading-relaxed text-slate-800">{activeStep.explanation}</p>
              <div className="grid grid-cols-2 gap-2 pt-1 text-[11px] text-slate-700 sm:grid-cols-3 lg:grid-cols-6">
                <div>
                  <span className="block text-slate-500">Devices</span>
                  <strong>{activeStep.unitCount.toLocaleString()}</strong>
                </div>
                <div>
                  <span className="block text-slate-500">Original Hours</span>
                  <strong>{activeStep.originalWindowLabel}</strong>
                </div>
                <div>
                  <span className="block text-slate-500">Optimized Hours</span>
                  <strong className="text-emerald-800">{activeStep.optimizedWindowLabel}</strong>
                </div>
                <div>
                  <span className="block text-slate-500">Power Shifted</span>
                  <strong>{formatPower(activeStep.powerShiftedKw)}</strong>
                </div>
                <div>
                  <span className="block text-slate-500">Energy Shifted</span>
                  <strong>{formatEnergy(activeStep.energyShiftedKwh)}</strong>
                </div>
                <div>
                  <span className="block text-slate-500">Req / Delivered</span>
                  <strong>
                    {formatEnergy(activeStep.requiredEnergyKwh)} /{" "}
                    {formatEnergy(activeStep.deliveredEnergyKwh)}
                  </strong>
                </div>
              </div>
            </div>
          </div>
        ) : (
          <p className="text-xs text-slate-700">
            <strong>Initial Original Schedule:</strong> All devices are currently shown at their
            original unoptimized operating hours. Click <strong>Play Optimization</strong> or{" "}
            <strong>Forward</strong> to watch how the MILP solver shifts loads off the peak.
          </p>
        )}
      </div>

      {/* Color Legend */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-700">
        <span className="font-semibold text-slate-900">
          24-Hour Animated Device Shifting Timeline
        </span>
        <div className="flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-3 w-3 rounded-sm bg-orange-400" aria-hidden="true" />
            Original Hours
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-3 w-3 rounded-sm bg-emerald-600" aria-hidden="true" />
            Optimized Hours
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-3 w-3 rounded-sm bg-sky-600" aria-hidden="true" />
            Unchanged / Overlap
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-3 w-3 rounded-sm bg-slate-200" aria-hidden="true" />
            Inactive
          </span>
        </div>
      </div>

      {/* 24-Hour Animated Grid */}
      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white p-3">
        <div className="min-w-[800px] space-y-2">
          <div className="flex items-center gap-3 border-b border-slate-200 pb-1.5 text-[10px] font-semibold text-slate-500">
            <div className="w-64 shrink-0">Device Group &amp; Fleet Size</div>
            <div className="grid flex-1 grid-cols-24 gap-0.5 text-center">
              {HOURS.map((h) => (
                <div key={h}>{String(h).padStart(2, "0")}</div>
              ))}
            </div>
          </div>

          {steps.map((step, idx) => {
            const hasMoved = idx < completedSteps;
            const isCurrent = idx === completedSteps - 1;
            const sample = step.devices[0]!;
            const transitionCls = reducedMotion ? "" : "transition-all duration-500";

            return (
              <div
                key={`${step.category}-${step.stepIndex}`}
                className={`flex items-center gap-3 rounded-lg px-2 py-1.5 ${
                  isCurrent ? "bg-sky-50 ring-1 ring-sky-300" : ""
                } ${transitionCls}`}
              >
                <div className="flex w-64 shrink-0 items-center gap-2.5">
                  <DeviceLogo category={step.category} active={isCurrent && step.changed} size="sm" />
                  <div className="min-w-0">
                    <p className="truncate text-xs font-bold text-slate-900">
                      {step.categoryLabel} ({step.unitCount.toLocaleString()})
                    </p>
                    <p className="truncate text-[10px] text-slate-500">
                      {!step.changed
                        ? "No change required."
                        : hasMoved
                        ? `Moved -> ${step.optimizedWindowLabel}`
                        : `Original: ${step.originalWindowLabel}`}
                    </p>
                  </div>
                </div>

                <div className="grid flex-1 grid-cols-24 gap-0.5">
                  {HOURS.map((h) => {
                    const origOn = (sample.original_schedule[h] ?? 0) === 1;
                    const optOn = (sample.optimized_schedule[h] ?? 0) === 1;

                    let cls = "bg-slate-200";
                    let label = "Inactive";

                    if (!hasMoved) {
                      if (origOn) {
                        cls = step.changed ? "bg-orange-400" : "bg-sky-600";
                        label = step.changed ? "Original Schedule" : "Unchanged Schedule";
                      }
                    } else if (origOn && optOn) {
                      cls = "bg-sky-600";
                      label = "Unchanged / Overlap";
                    } else if (!origOn && optOn) {
                      cls = "bg-emerald-600";
                      label = "Optimized Operating Hour";
                    } else if (origOn && !optOn) {
                      cls = "bg-orange-200 border border-orange-400";
                      label = "Vacated Original Hour";
                    }

                    return (
                      <div
                        key={h}
                        title={`${step.categoryLabel} · ${String(h).padStart(2, "0")}:00 — ${label}`}
                        className={`h-5 rounded-[3px] ${cls} ${transitionCls}`}
                      />
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
