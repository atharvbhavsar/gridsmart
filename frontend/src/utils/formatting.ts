import type { OptimizationStatus, RiskLevel } from "../types/api";

export function formatKw(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "N/A";
  }
  return `${value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })} kW`;
}

export function formatKwh(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "N/A";
  }
  return `${value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })} kWh`;
}

export function formatMw(valueKw: number | null | undefined, digits = 2): string {
  if (valueKw === null || valueKw === undefined || !Number.isFinite(valueKw)) {
    return "N/A";
  }
  const mw = valueKw / 1000;
  return `${mw.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })} MW`;
}

export function formatMwh(valueKwh: number | null | undefined, digits = 2): string {
  if (valueKwh === null || valueKwh === undefined || !Number.isFinite(valueKwh)) {
    return "N/A";
  }
  const mwh = valueKwh / 1000;
  return `${mwh.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })} MWh`;
}

export function formatSmartPower(valueKw: number | null | undefined): string {
  if (valueKw === null || valueKw === undefined || !Number.isFinite(valueKw)) {
    return "N/A";
  }
  if (Math.abs(valueKw) < 1000) {
    return formatKw(valueKw, 1);
  }
  return formatMw(valueKw, 2);
}

export function formatSmartEnergy(valueKwh: number | null | undefined): string {
  if (valueKwh === null || valueKwh === undefined || !Number.isFinite(valueKwh)) {
    return "N/A";
  }
  if (Math.abs(valueKwh) < 1000) {
    return formatKwh(valueKwh, 1);
  }
  return formatMwh(valueKwh, 2);
}

export function formatShortHour(isoTimestamp: string): string {
  const match = /T(\d{2}:\d{2})/.exec(isoTimestamp);
  if (match && match[1]) {
    return match[1];
  }
  const spaceMatch = /\s(\d{2}:\d{2})/.exec(isoTimestamp);
  return spaceMatch && spaceMatch[1] ? spaceMatch[1] : isoTimestamp;
}

export interface DeviceFormInput {
  device_id: string;
  rated_power_kw: number;
  required_duration_hours: number;
  allowed_intervals: number[];
  interruptible: boolean;
  original_schedule: number[];
  enabled: boolean;
}

export interface DeviceValidationErrors {
  device_id?: string;
  rated_power_kw?: string;
  required_duration_hours?: string;
  allowed_intervals?: string;
  original_schedule?: string;
}

export function isContiguousSchedule(schedule: number[]): boolean {
  const ones = schedule
    .map((val, idx) => (val === 1 ? idx : -1))
    .filter((idx) => idx >= 0);
  if (ones.length <= 1) return true;
  for (let i = 0; i < ones.length - 1; i += 1) {
    if ((ones[i + 1] ?? -1) - (ones[i] ?? -1) !== 1) return false;
  }
  return true;
}

export function validateDeviceInput(input: DeviceFormInput): DeviceValidationErrors {
  const errors: DeviceValidationErrors = {};
  if (!input.device_id.trim()) {
    errors.device_id = "Device identifier is required.";
  }
  if (!Number.isFinite(input.rated_power_kw) || input.rated_power_kw <= 0) {
    errors.rated_power_kw = "Rated power must be greater than 0 kW.";
  }
  if (
    !Number.isInteger(input.required_duration_hours) ||
    input.required_duration_hours < 1 ||
    input.required_duration_hours > 24
  ) {
    errors.required_duration_hours = "Duration must be an integer between 1 and 24 hours.";
  }
  if (input.allowed_intervals.length === 0) {
    errors.allowed_intervals = "Select at least one allowed hour in [0, 23].";
  } else if (
    input.enabled &&
    input.allowed_intervals.length < input.required_duration_hours
  ) {
    errors.allowed_intervals = `Allowed window (${input.allowed_intervals.length}h) is shorter than required duration (${input.required_duration_hours}h).`;
  }

  const activeHours = input.original_schedule
    .map((v, idx) => (v === 1 ? idx : -1))
    .filter((h) => h >= 0);

  if (!input.enabled) {
    if (activeHours.length > 0) {
      errors.original_schedule = "Disabled devices must have 0 active hours in original schedule.";
    }
    return errors;
  }

  if (activeHours.length !== input.required_duration_hours) {
    errors.original_schedule = `Original schedule has ${activeHours.length} active hour(s); must equal required duration (${input.required_duration_hours}h).`;
  } else {
    const allowedSet = new Set(input.allowed_intervals);
    const outOfWindow = activeHours.filter((h) => !allowedSet.has(h));
    if (outOfWindow.length > 0) {
      errors.original_schedule = `Active hour(s) [${outOfWindow.join(", ")}] fall outside allowed intervals.`;
    } else if (!input.interruptible && !isContiguousSchedule(input.original_schedule)) {
      errors.original_schedule =
        "Non-interruptible device must have a single contiguous block of active hours.";
    }
  }
  return errors;
}

export function riskLabelText(risk: RiskLevel): string {
  switch (risk) {
    case "normal":
      return "NORMAL";
    case "high":
      return "HIGH RISK";
    case "critical":
      return "CRITICAL";
    case "overload":
      return "OVERLOAD";
    case "unknown_capacity":
      return "CAPACITY UNKNOWN";
  }
}

export function solverStatusLabelText(status: OptimizationStatus): string {
  return status.toUpperCase();
}

export function formatShortDate(isoTimestamp: string): string {
  const datePart = isoTimestamp.slice(0, 10);
  const hourPart = formatShortHour(isoTimestamp);
  return `${datePart} ${hourPart}`;
}

export function downloadCsv(
  filename: string,
  headers: string[],
  rows: (string | number | boolean | null | undefined)[][]
): void {
  const escapeCell = (cell: string | number | boolean | null | undefined): string => {
    if (cell === null || cell === undefined) return "";
    const raw = String(cell);
    if (/[",\n\r]/.test(raw)) {
      return `"${raw.replace(/"/g, '""')}"`;
    }
    return raw;
  };
  const csvContent = [
    headers.map(escapeCell).join(","),
    ...rows.map((row) => row.map(escapeCell).join(",")),
  ].join("\n");
  const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}
