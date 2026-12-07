import type {
  DeviceScheduleComparison,
  DeviceType,
  OptimizationResult,
} from "../../types/api";
import { formatMw, formatMwh } from "../../utils/formatting";
import { extractUnitCount } from "./simulationEngine";

export type DeviceCategoryKey =
  | "ev_charger"
  | "washing_machine"
  | "water_heater"
  | "water_pump"
  | "other";

export const CATEGORY_LABELS: Record<DeviceCategoryKey, string> = {
  ev_charger: "EV Chargers",
  washing_machine: "Washing Machines",
  water_heater: "Water Heaters",
  water_pump: "Water Pumps",
  other: "Other Flexible Devices",
};

const SINGULAR_LABELS: Record<DeviceCategoryKey, string> = {
  ev_charger: "EV Charger",
  washing_machine: "Washing Machine",
  water_heater: "Water Heater",
  water_pump: "Water Pump",
  other: "Flexible Device",
};

export function toCategoryKey(deviceType: string): DeviceCategoryKey {
  if (
    deviceType === "ev_charger" ||
    deviceType === "washing_machine" ||
    deviceType === "water_heater" ||
    deviceType === "water_pump"
  ) {
    return deviceType;
  }
  return "other";
}

function formatHour(h: number): string {
  return `${String(h % 24).padStart(2, "0")}:00`;
}

function formatEndHour(h: number): string {
  const next = h + 1;
  return next === 24 ? "24:00" : `${String(next).padStart(2, "0")}:00`;
}

/**
 * Format a binary 24h schedule cleanly:
 * - Non-interruptible devices show a single continuous window (e.g. "18:00 - 21:00").
 * - Interruptible devices show all separate contiguous blocks (e.g. "01:00-02:00, 04:00-06:00").
 */
export function formatOperatingWindow(
  schedule: number[],
  interruptible: boolean
): string {
  const active = schedule
    .map((v, idx) => (v === 1 ? idx : -1))
    .filter((idx) => idx >= 0);

  if (active.length === 0) {
    return "Off";
  }

  const runs: { start: number; end: number }[] = [];
  let runStart = active[0]!;
  let prev = active[0]!;
  for (let i = 1; i < active.length; i += 1) {
    const cur = active[i]!;
    if (cur === prev + 1) {
      prev = cur;
    } else {
      runs.push({ start: runStart, end: prev });
      runStart = cur;
      prev = cur;
    }
  }
  runs.push({ start: runStart, end: prev });

  if (!interruptible && runs.length === 1) {
    const r = runs[0]!;
    return `${formatHour(r.start)} – ${formatEndHour(r.end)}`;
  }
  return runs.map((r) => `${formatHour(r.start)}–${formatEndHour(r.end)}`).join(", ");
}

/** Convert technical fleet/device IDs into readable display names. */
export function humanReadableDeviceName(
  deviceId: string,
  deviceType: DeviceType
): string {
  const cat = toCategoryKey(deviceType);
  const fleetMatch = /^fleet_[a-z]+_[a-z_]+_(\d+)_x(\d+)$/i.exec(deviceId);
  if (fleetMatch) {
    const blockNum = Number(fleetMatch[1]);
    const unitCount = Number(fleetMatch[2]);
    return `${CATEGORY_LABELS[cat]} Fleet #${blockNum} (${unitCount.toLocaleString()} units)`;
  }

  const simMatch = /^(?:low|medium|high)_[a-z_]+_(\d+)$/i.exec(deviceId);
  if (simMatch) {
    return `${SINGULAR_LABELS[cat]} #${Number(simMatch[1])}`;
  }

  return deviceId
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export interface ScheduleSubgroup {
  originalWindow: string;
  optimizedWindow: string;
  count: number;
  unitCount: number;
  changed: boolean;
  shiftHours: number;
}

export interface DeviceCategorySummary {
  category: DeviceCategoryKey;
  label: string;
  deviceCount: number;
  totalUnits: number;
  enabledCount: number;
  totalRatedKw: number;
  requiredEnergyKwh: number;
  deliveredEnergyKwh: number;
  constraintsSatisfied: boolean;
  rescheduledCount: number;
  unchangedCount: number;
  scheduleSubgroups: ScheduleSubgroup[];
}

export function groupDevicesByCategory(
  comparisons: DeviceScheduleComparison[]
): DeviceCategorySummary[] {
  const order: DeviceCategoryKey[] = [
    "ev_charger",
    "washing_machine",
    "water_heater",
    "water_pump",
    "other",
  ];
  const buckets = new Map<DeviceCategoryKey, DeviceScheduleComparison[]>();
  for (const key of order) {
    buckets.set(key, []);
  }
  for (const item of comparisons) {
    const key = toCategoryKey(item.device_type);
    buckets.get(key)!.push(item);
  }

  const summaries: DeviceCategorySummary[] = [];
  for (const key of order) {
    const items = buckets.get(key)!;
    if (items.length === 0) continue;

    let enabledCount = 0;
    let totalUnits = 0;
    let totalRatedKw = 0;
    let requiredEnergyKwh = 0;
    let deliveredEnergyKwh = 0;
    let constraintsSatisfied = true;
    let rescheduledCount = 0;
    let unchangedCount = 0;

    const subgroupMap = new Map<string, ScheduleSubgroup>();

    for (const dev of items) {
      const units = extractUnitCount(dev.device_id);
      totalUnits += units;
      if (dev.enabled) {
        enabledCount += 1;
        totalRatedKw += dev.rated_power_kw;
        requiredEnergyKwh += dev.required_energy_kwh;
        deliveredEnergyKwh += dev.delivered_energy_kwh;
        if (Math.abs(dev.delivered_energy_kwh - dev.required_energy_kwh) > 1e-2) {
          constraintsSatisfied = false;
        }
      }

      const changed = dev.original_schedule.some(
        (v, idx) => v !== (dev.optimized_schedule[idx] ?? 0)
      );
      if (changed) {
        rescheduledCount += 1;
      } else {
        unchangedCount += 1;
      }

      const origWin = dev.enabled
        ? formatOperatingWindow(dev.original_schedule, dev.interruptible)
        : "Disabled";
      const optWin = dev.enabled
        ? formatOperatingWindow(dev.optimized_schedule, dev.interruptible)
        : "Disabled";
      const mapKey = `${origWin}|||${optWin}|||${dev.start_shift_hours}`;
      const existing = subgroupMap.get(mapKey);
      if (existing) {
        existing.count += 1;
        existing.unitCount += units;
      } else {
        subgroupMap.set(mapKey, {
          originalWindow: origWin,
          optimizedWindow: optWin,
          count: 1,
          unitCount: units,
          changed,
          shiftHours: dev.start_shift_hours,
        });
      }
    }

    summaries.push({
      category: key,
      label: CATEGORY_LABELS[key],
      deviceCount: items.length,
      totalUnits,
      enabledCount,
      totalRatedKw,
      requiredEnergyKwh,
      deliveredEnergyKwh,
      constraintsSatisfied,
      rescheduledCount,
      unchangedCount,
      scheduleSubgroups: Array.from(subgroupMap.values()).sort((a, b) => {
        if (a.changed !== b.changed) return a.changed ? -1 : 1;
        return b.unitCount - a.unitCount;
      }),
    });
  }

  return summaries;
}

export function computeShiftedEnergyKwh(result: OptimizationResult): number {
  let shifted = 0;
  for (let h = 0; h < result.original_flexible_kw.length; h += 1) {
    const orig = result.original_flexible_kw[h] ?? 0;
    const opt = result.optimized_flexible_kw[h] ?? 0;
    if (orig > opt) {
      shifted += orig - opt;
    }
  }
  return shifted;
}

export function computePeakReductionPct(
  originalPeakKw: number,
  optimizedPeakKw: number | null
): number | null {
  if (optimizedPeakKw === null || originalPeakKw <= 0) {
    return originalPeakKw === 0 && optimizedPeakKw === 0 ? 0 : null;
  }
  return ((originalPeakKw - optimizedPeakKw) / originalPeakKw) * 100;
}

export function buildOptimizationExplanation(result: OptimizationResult): string {
  if (result.status === "infeasible" || result.optimized_peak_kw === null || !result.is_valid_schedule) {
    return `Optimization could not produce a valid schedule (${result.status.toUpperCase()}): ${result.diagnostics.message}`;
  }

  const origPeakMw = formatMw(result.original_peak_kw);
  const optPeakMw = formatMw(result.optimized_peak_kw);
  const shavedKw = result.original_peak_kw - result.optimized_peak_kw;
  const pct = computePeakReductionPct(result.original_peak_kw, result.optimized_peak_kw) ?? 0;
  const shiftedKwh = computeShiftedEnergyKwh(result);
  const flexEnergyKwh = result.original_flexible_kw.reduce((acc, v) => acc + v, 0);
  const flexShareOfDayPct =
    result.original_total_kwh > 0 ? (flexEnergyKwh / result.original_total_kwh) * 100 : 0;

  if (pct < 1.5) {
    return (
      `Peak demand decreased modestly from ${origPeakMw} to ${optPeakMw} (${pct.toFixed(2)}%, ` +
      `${formatMw(shavedKw)} shaved) while shifting ${formatMwh(shiftedKwh)}. ` +
      `Reduction is limited because flexible devices represent ${flexShareOfDayPct.toFixed(2)}% of total daily energy ` +
      `(${formatMwh(flexEnergyKwh)} out of ${formatMwh(result.original_total_kwh)}) within allowed operating windows.`
    );
  }

  return (
    `Peak demand dropped from ${origPeakMw} to ${optPeakMw} — a ${pct.toFixed(2)}% reduction ` +
    `(${formatMw(shavedKw)} shaved) — by shifting ${formatMwh(shiftedKwh)} of flexible load out of peak hours ` +
    `while delivering 100% of required daily energy (${formatMwh(result.optimized_total_kwh)}).`
  );
}
