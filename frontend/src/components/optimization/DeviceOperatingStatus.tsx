import { formatKw, formatMw } from "../../utils/formatting";
import { DeviceLogo } from "./DeviceLogo";
import type { CategoryHourStatus } from "./simulationEngine";

export function DeviceOperatingStatus({ status }: { status: CategoryHourStatus }) {
  const isRunning = status.runningUnits > 0;
  const powerLabel =
    status.runningPowerKw >= 1000
      ? formatMw(status.runningPowerKw, 2)
      : formatKw(status.runningPowerKw, 1);

  return (
    <div
      className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs transition-colors ${
        isRunning
          ? "border-emerald-200 bg-emerald-50/70 text-slate-900"
          : "border-slate-200 bg-slate-50/60 text-slate-500"
      }`}
    >
      <div className="flex items-center gap-2.5">
        <DeviceLogo category={status.category} active={isRunning} size="sm" />
        <div>
          <p className="font-semibold text-slate-900">{status.label}</p>
          <p className="text-[11px]">
            {isRunning ? (
              <span className="font-semibold text-emerald-800">
                {status.runningUnits.toLocaleString()} operating ({powerLabel})
              </span>
            ) : (
              <span>0 operating (Idle)</span>
            )}
          </p>
        </div>
      </div>

      <span
        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
          isRunning
            ? "bg-emerald-600 text-white"
            : "bg-slate-200 text-slate-600"
        }`}
      >
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            isRunning ? "bg-white" : "bg-slate-400"
          }`}
          aria-hidden="true"
        />
        {isRunning ? "Active" : "Idle"}
      </span>
    </div>
  );
}
