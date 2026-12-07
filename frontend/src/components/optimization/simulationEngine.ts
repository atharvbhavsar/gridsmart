import type {
  DeviceScheduleComparison,
  DeviceType,
  OptimizationResult,
} from "../../types/api";
import { formatKw, formatKwh, formatMw, formatMwh } from "../../utils/formatting";
import {
  CATEGORY_LABELS,
  computePeakReductionPct,
  toCategoryKey,
  type DeviceCategoryKey,
} from "./optimizationUtils";

export interface ShiftActionStep {
  stepIndex: number;
  category: DeviceCategoryKey;
  categoryLabel: string;
  deviceType: DeviceType;
  interruptible: boolean;
  devices: DeviceScheduleComparison[];
  blockCount: number;
  unitCount: number;
  totalRatedKw: number;
  requiredEnergyKwh: number;
  deliveredEnergyKwh: number;
  powerShiftedKw: number;
  energyShiftedKwh: number;
  changed: boolean;
  originalWindowLabel: string;
  optimizedWindowLabel: string;
  explanation: string;
}

export interface SimulationStepState {
  completedSteps: number;
  totalSteps: number;
  currentTotalKw: number[];
  currentFlexibleKw: number[];
  originalPeakKw: number;
  currentPeakKw: number;
  finalOptimizedPeakKw: number;
  currentReductionKw: number;
  currentReductionPct: number;
  totalDailyEnergyKwh: number;
  isInitialState: boolean;
  isTransitionState: boolean;
  isFinalState: boolean;
  activeStep: ShiftActionStep | null;
}

export interface CategoryHourStatus {
  category: DeviceCategoryKey;
  label: string;
  runningUnits: number;
  totalUnits: number;
  runningPowerKw: number;
}

export interface DayPlaybackSide {
  backgroundKw: number;
  flexibleKw: number;
  totalKw: number;
  utilizationPct: number | null;
  exceedsCapacity: boolean;
  categories: CategoryHourStatus[];
}

export interface DayPlaybackState {
  hour: number;
  timeLabel: string;
  capacityKw: number | null;
  before: DayPlaybackSide;
  after: DayPlaybackSide;
}

/** Extract physical unit count from fleet IDs like fleet_medium_ev_charger_01_x275, else 1. */
export function extractUnitCount(deviceId: string): number {
  const match = /_x(\d+)$/i.exec(deviceId.trim());
  if (match && match[1]) {
    const parsed = Number(match[1]);
    if (Number.isFinite(parsed) && parsed >= 1) {
      return parsed;
    }
  }
  return 1;
}

function format12Hour(h: number): string {
  const normalized = h % 24;
  if (normalized === 0) return h === 24 ? "12:00 AM (next day)" : "12:00 AM";
  if (normalized === 12) return "12:00 PM";
  if (normalized < 12) return `${normalized}:00 AM`;
  return `${normalized - 12}:00 PM`;
}

function extractRuns(schedule: number[]): { start: number; end: number }[] {
  const active = schedule
    .map((v, idx) => (v === 1 ? idx : -1))
    .filter((idx) => idx >= 0);
  if (active.length === 0) return [];
  const runs: { start: number; end: number }[] = [];
  let start = active[0]!;
  let prev = active[0]!;
  for (let i = 1; i < active.length; i += 1) {
    const cur = active[i]!;
    if (cur === prev + 1) {
      prev = cur;
    } else {
      runs.push({ start, end: prev + 1 });
      start = cur;
      prev = cur;
    }
  }
  runs.push({ start, end: prev + 1 });
  return runs;
}

export function formatReadableIntervals(
  schedule: number[],
  interruptible: boolean
): string {
  const runs = extractRuns(schedule);
  if (runs.length === 0) return "Off";
  if (!interruptible && runs.length === 1) {
    const r = runs[0]!;
    return `${format12Hour(r.start)} to ${format12Hour(r.end)}`;
  }
  return runs
    .map((r) => `${format12Hour(r.start)} to ${format12Hour(r.end)}`)
    .join(" and ");
}

function formatPowerShort(kw: number): string {
  return Math.abs(kw) >= 1000 ? formatMw(kw, 2) : formatKw(kw, 1);
}

function formatEnergyShort(kwh: number): string {
  return Math.abs(kwh) >= 1000 ? formatMwh(kwh, 2) : formatKwh(kwh, 1);
}

/**
 * Group identical device transitions into ordered animation steps.
 * Devices with different schedules are NEVER merged into one group.
 */
export function buildShiftSteps(result: OptimizationResult): ShiftActionStep[] {
  const enabledDevices = result.device_comparisons.filter((d) => d.enabled);
  const groups = new Map<string, DeviceScheduleComparison[]>();

  for (const dev of enabledDevices) {
    const origKey = dev.original_schedule.join("");
    const optKey = dev.optimized_schedule.join("");
    const key = `${dev.device_type}|${dev.interruptible ? "1" : "0"}|${origKey}|${optKey}`;
    const existing = groups.get(key);
    if (existing) {
      existing.push(dev);
    } else {
      groups.set(key, [dev]);
    }
  }

  const rawSteps: Omit<ShiftActionStep, "stepIndex">[] = [];

  for (const devs of groups.values()) {
    const sample = devs[0]!;
    const cat = toCategoryKey(sample.device_type);
    const catLabel = CATEGORY_LABELS[cat];
    const unitCount = devs.reduce((acc, d) => acc + extractUnitCount(d.device_id), 0);
    const totalRatedKw = devs.reduce((acc, d) => acc + d.rated_power_kw, 0);
    const requiredEnergyKwh = devs.reduce((acc, d) => acc + d.required_energy_kwh, 0);
    const deliveredEnergyKwh = devs.reduce((acc, d) => acc + d.delivered_energy_kwh, 0);

    const changed = sample.original_schedule.some(
      (v, idx) => v !== (sample.optimized_schedule[idx] ?? 0)
    );

    let shiftedHours = 0;
    for (let h = 0; h < 24; h += 1) {
      if ((sample.original_schedule[h] ?? 0) === 1 && (sample.optimized_schedule[h] ?? 0) === 0) {
        shiftedHours += 1;
      }
    }
    const powerShiftedKw = changed ? totalRatedKw : 0;
    const energyShiftedKwh = changed ? totalRatedKw * shiftedHours : 0;

    const origLabel = formatReadableIntervals(sample.original_schedule, sample.interruptible);
    const optLabel = formatReadableIntervals(sample.optimized_schedule, sample.interruptible);

    const subject = `${unitCount.toLocaleString()} ${catLabel.toLowerCase()}`;
    const explanation = changed
      ? `${subject} (${formatPowerShort(totalRatedKw)}) were originally scheduled from ${origLabel}. ` +
        `Their optimized operating ${sample.interruptible ? "intervals are" : "window is"} ${optLabel}, ` +
        `shifting ${formatEnergyShort(energyShiftedKwh)} out of peak periods.`
      : `${subject} (${formatPowerShort(totalRatedKw)}) remained at ${origLabel}. No change required.`;

    rawSteps.push({
      category: cat,
      categoryLabel: catLabel,
      deviceType: sample.device_type,
      interruptible: sample.interruptible,
      devices: devs,
      blockCount: devs.length,
      unitCount,
      totalRatedKw,
      requiredEnergyKwh,
      deliveredEnergyKwh,
      powerShiftedKw,
      energyShiftedKwh,
      changed,
      originalWindowLabel: origLabel,
      optimizedWindowLabel: optLabel,
      explanation,
    });
  }

  // Sort: rescheduled groups first (largest energy shifted first), then unchanged groups
  rawSteps.sort((a, b) => {
    if (a.changed !== b.changed) return a.changed ? -1 : 1;
    return b.energyShiftedKwh - a.energyShiftedKwh || b.totalRatedKw - a.totalRatedKw;
  });

  return rawSteps.map((step, idx) => ({
    ...step,
    stepIndex: idx + 1,
  }));
}

/**
 * Recompute exact 24h demand profile after `completedSteps` device-group transitions.
 * Uses unrounded backend values and never double-counts flexible loads.
 */
export function computeSimulationState(
  result: OptimizationResult,
  steps: ShiftActionStep[],
  completedSteps: number
): SimulationStepState {
  const clamped = Math.max(0, Math.min(completedSteps, steps.length));
  const movedDeviceIds = new Set<string>();
  for (let i = 0; i < clamped; i += 1) {
    for (const dev of steps[i]!.devices) {
      movedDeviceIds.add(dev.device_id);
    }
  }

  const flexKw = Array.from({ length: 24 }, () => 0);
  for (const dev of result.device_comparisons) {
    if (!dev.enabled) continue;
    const sched = movedDeviceIds.has(dev.device_id)
      ? dev.optimized_schedule
      : dev.original_schedule;
    for (let h = 0; h < 24; h += 1) {
      if ((sched[h] ?? 0) === 1) {
        flexKw[h] = (flexKw[h] ?? 0) + dev.rated_power_kw;
      }
    }
  }

  const totalKw = Array.from({ length: 24 }, (_, h) => {
    return (result.background_demand_kw[h] ?? 0) + (flexKw[h] ?? 0);
  });

  const originalPeakKw = result.original_peak_kw;
  const currentPeakKw = Math.max(...totalKw);
  const finalOptimizedPeakKw = result.optimized_peak_kw ?? originalPeakKw;
  const currentReductionKw = originalPeakKw - currentPeakKw;
  const currentReductionPct = computePeakReductionPct(originalPeakKw, currentPeakKw) ?? 0;
  const totalDailyEnergyKwh = totalKw.reduce((acc, v) => acc + v, 0);

  return {
    completedSteps: clamped,
    totalSteps: steps.length,
    currentTotalKw: totalKw,
    currentFlexibleKw: flexKw,
    originalPeakKw,
    currentPeakKw,
    finalOptimizedPeakKw,
    currentReductionKw,
    currentReductionPct,
    totalDailyEnergyKwh,
    isInitialState: clamped === 0,
    isTransitionState: clamped > 0 && clamped < steps.length,
    isFinalState: clamped === steps.length,
    activeStep: clamped > 0 ? steps[clamped - 1]! : null,
  };
}

const PLAYBACK_CATEGORIES: DeviceCategoryKey[] = [
  "ev_charger",
  "washing_machine",
  "water_heater",
  "water_pump",
];

function computeSideAtHour(
  result: OptimizationResult,
  hour: number,
  mode: "before" | "after",
  capacityKw: number | null
): DayPlaybackSide {
  const backgroundKw = result.background_demand_kw[hour] ?? 0;
  const flexibleKw =
    mode === "before"
      ? (result.original_flexible_kw[hour] ?? 0)
      : (result.optimized_flexible_kw[hour] ?? 0);
  const totalKw =
    mode === "before"
      ? (result.original_total_kw[hour] ?? backgroundKw + flexibleKw)
      : (result.optimized_total_kw[hour] ?? backgroundKw + flexibleKw);

  const catMap = new Map<
    DeviceCategoryKey,
    { runningUnits: number; totalUnits: number; runningPowerKw: number }
  >();
  for (const key of PLAYBACK_CATEGORIES) {
    catMap.set(key, { runningUnits: 0, totalUnits: 0, runningPowerKw: 0 });
  }

  for (const dev of result.device_comparisons) {
    const key = toCategoryKey(dev.device_type);
    const entry = catMap.get(key);
    if (!entry) continue;
    const units = extractUnitCount(dev.device_id);
    if (dev.enabled) {
      entry.totalUnits += units;
      const sched = mode === "before" ? dev.original_schedule : dev.optimized_schedule;
      if ((sched[hour] ?? 0) === 1) {
        entry.runningUnits += units;
        entry.runningPowerKw += dev.rated_power_kw;
      }
    }
  }

  const utilizationPct =
    capacityKw !== null && capacityKw > 0 ? (totalKw / capacityKw) * 100 : null;
  const exceedsCapacity = capacityKw !== null && totalKw > capacityKw + 1e-6;

  return {
    backgroundKw,
    flexibleKw,
    totalKw,
    utilizationPct,
    exceedsCapacity,
    categories: PLAYBACK_CATEGORIES.map((cat) => {
      const stats = catMap.get(cat)!;
      return {
        category: cat,
        label: CATEGORY_LABELS[cat],
        ...stats,
      };
    }),
  };
}

export function computeHourlyPlaybackState(
  result: OptimizationResult,
  hour: number
): DayPlaybackState {
  const h = Math.max(0, Math.min(23, Math.floor(hour)));
  const capacityKw = result.diagnostics.hard_capacity_kw;
  return {
    hour: h,
    timeLabel: `${String(h).padStart(2, "0")}:00`,
    capacityKw,
    before: computeSideAtHour(result, h, "before", capacityKw),
    after: computeSideAtHour(result, h, "after", capacityKw),
  };
}
