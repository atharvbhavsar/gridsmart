import { describe, expect, it } from "vitest";
import {
  formatKw,
  formatKwh,
  formatMw,
  formatMwh,
  isContiguousSchedule,
  riskLabelText,
  solverStatusLabelText,
  validateDeviceInput,
} from "./utils/formatting";
import {
  computePeakReductionPct,
  formatOperatingWindow,
  groupDevicesByCategory,
  humanReadableDeviceName,
} from "./components/optimization/optimizationUtils";
import {
  buildShiftSteps,
  computeHourlyPlaybackState,
  computeSimulationState,
  extractUnitCount,
} from "./components/optimization/simulationEngine";
import type { OptimizationResult } from "./types/api";

function makeBinarySchedule(activeHours: number[]): number[] {
  const arr = Array.from({ length: 24 }, () => 0);
  for (const h of activeHours) {
    arr[h] = 1;
  }
  return arr;
}

describe("formatting utilities and device validation", () => {
  it("formats kW and kWh values with clear units and handles nullish inputs", () => {
    expect(formatKw(34567.8)).toContain("kW");
    expect(formatKwh(1200)).toContain("kWh");
    expect(formatKw(null)).toBe("N/A");
    expect(formatKwh(undefined)).toBe("N/A");
  });

  it("checks contiguous schedules for non-interruptible loads", () => {
    expect(isContiguousSchedule(makeBinarySchedule([2, 3, 4]))).toBe(true);
    expect(isContiguousSchedule(makeBinarySchedule([2, 4]))).toBe(false);
    expect(isContiguousSchedule(makeBinarySchedule([2]))).toBe(true);
  });

  it("accepts a valid enabled device schedule", () => {
    const errors = validateDeviceInput({
      device_id: "sim_ev_001",
      rated_power_kw: 250,
      required_duration_hours: 2,
      allowed_intervals: [1, 2, 3],
      interruptible: false,
      original_schedule: makeBinarySchedule([1, 2]),
      enabled: true,
    });
    expect(Object.keys(errors)).toHaveLength(0);
  });

  it("rejects empty device ID, non-positive power, insufficient window, and invalid schedule", () => {
    const errors = validateDeviceInput({
      device_id: "   ",
      rated_power_kw: 0,
      required_duration_hours: 3,
      allowed_intervals: [1, 2],
      interruptible: false,
      original_schedule: makeBinarySchedule([1, 4]),
      enabled: true,
    });
    expect(errors.device_id).toBeDefined();
    expect(errors.rated_power_kw).toBeDefined();
    expect(errors.allowed_intervals).toBeDefined();
    expect(errors.original_schedule).toBeDefined();
  });

  it("rejects nonzero schedule when device is disabled", () => {
    const errors = validateDeviceInput({
      device_id: "sim_pump_01",
      rated_power_kw: 150,
      required_duration_hours: 1,
      allowed_intervals: [0, 1],
      interruptible: true,
      original_schedule: makeBinarySchedule([0]),
      enabled: false,
    });
    expect(errors.original_schedule).toMatch(/Disabled devices/i);
  });

  it("provides clear non-color risk and solver text labels", () => {
    expect(riskLabelText("critical")).toBe("CRITICAL");
    expect(riskLabelText("unknown_capacity")).toBe("CAPACITY UNKNOWN");
    expect(solverStatusLabelText("infeasible")).toBe("INFEASIBLE");
    expect(solverStatusLabelText("optimal")).toBe("OPTIMAL");
  });

  it("formats MW and MWh conversions accurately and formats device groups cleanly", () => {
    expect(formatMw(368000)).toContain("368.00 MW");
    expect(formatMwh(6480000)).toContain("MWh");
    expect(computePeakReductionPct(0, 0)).toBe(0);
    expect(computePeakReductionPct(520, 450)).toBeCloseTo(13.4615, 3);

    expect(formatOperatingWindow(makeBinarySchedule([18, 19, 20]), false)).toBe("18:00 – 21:00");
    expect(formatOperatingWindow(makeBinarySchedule([1, 2, 5, 6]), true)).toBe(
      "01:00–03:00, 05:00–07:00"
    );
    expect(humanReadableDeviceName("fleet_medium_ev_charger_01_x215", "ev_charger")).toBe(
      "EV Chargers Fleet #1 (215 units)"
    );

    const grouped = groupDevicesByCategory([
      {
        device_id: "fleet_medium_ev_charger_01_x100",
        device_type: "ev_charger",
        enabled: true,
        interruptible: false,
        rated_power_kw: 740,
        required_energy_kwh: 1480,
        original_schedule: makeBinarySchedule([18, 19]),
        optimized_schedule: makeBinarySchedule([2, 3]),
        original_start_step: 18,
        optimized_start_step: 2,
        start_shift_hours: -16,
        delivered_energy_kwh: 1480,
      },
      {
        device_id: "fleet_medium_ev_charger_02_x100",
        device_type: "ev_charger",
        enabled: true,
        interruptible: false,
        rated_power_kw: 740,
        required_energy_kwh: 1480,
        original_schedule: makeBinarySchedule([19, 20]),
        optimized_schedule: makeBinarySchedule([4, 5]),
        original_start_step: 19,
        optimized_start_step: 4,
        start_shift_hours: -15,
        delivered_energy_kwh: 1480,
      },
    ]);
    expect(grouped).toHaveLength(1);
    expect(grouped[0]!.label).toBe("EV Chargers");
    expect(grouped[0]!.scheduleSubgroups).toHaveLength(2);
    expect(grouped[0]!.rescheduledCount).toBe(2);
  });

  it("verifies simulationEngine math invariants: exact endpoints, energy conservation, and 24h playback", () => {
    expect(extractUnitCount("fleet_medium_ev_charger_01_x275")).toBe(275);
    expect(extractUnitCount("sim_pump_001")).toBe(1);

    const bg = Array.from({ length: 24 }, (_, h) => (h === 18 ? 350000 : 220000));
    const evOrig = makeBinarySchedule([18, 19]);
    const evOpt = makeBinarySchedule([2, 3]);
    const whOrig = makeBinarySchedule([17, 18]);
    const whOpt = makeBinarySchedule([4, 6]); // interruptible split!
    const pumpSched = makeBinarySchedule([1]); // unchanged

    const origFlex = bg.map((_, h) => (evOrig[h]! * 2035 + whOrig[h]! * 900 + pumpSched[h]! * 300));
    const optFlex = bg.map((_, h) => (evOpt[h]! * 2035 + whOpt[h]! * 900 + pumpSched[h]! * 300));
    const origTot = bg.map((b, h) => b + origFlex[h]!);
    const optTot = bg.map((b, h) => b + optFlex[h]!);

    const mockResult: OptimizationResult = {
      optimization_id: "sim-math-1",
      scenario_id: "scen-1",
      run_id: "run-1",
      dataset_id: "uci_311",
      scenario_level: "medium",
      forecast_origin: "2014-07-24T00:00:00",
      horizon_hours: 24,
      timestamps: Array.from({ length: 24 }, (_, h) => `2014-07-24T${String(h).padStart(2, "0")}:00:00`),
      status: "optimal",
      is_valid_schedule: true,
      diagnostics: {
        solver_name: "HiGHS",
        status: "optimal",
        raw_lp_status: 1,
        raw_lp_status_label: "Optimal",
        raw_solution_status: 1,
        raw_solution_status_label: "Optimal",
        solve_time_seconds: 0.05,
        secondary_solve_time_seconds: 0.01,
        secondary_applied: true,
        binary_variable_count: 10,
        constraint_count: 20,
        time_limit_seconds: 30,
        hard_capacity_kw: 352000,
        validation_passed: true,
        message: "Optimal",
      },
      formulation_assumptions: "Hourly MILP",
      background_demand_kw: bg,
      original_flexible_kw: origFlex,
      original_total_kw: origTot,
      optimized_flexible_kw: optFlex,
      optimized_total_kw: optTot,
      original_peak_kw: Math.max(...origTot),
      optimized_peak_kw: Math.max(...optTot),
      peak_reduction_kw: Math.max(...origTot) - Math.max(...optTot),
      peak_reduction_pct: ((Math.max(...origTot) - Math.max(...optTot)) / Math.max(...origTot)) * 100,
      background_total_kwh: bg.reduce((a, b) => a + b, 0),
      original_total_kwh: origTot.reduce((a, b) => a + b, 0),
      optimized_total_kwh: optTot.reduce((a, b) => a + b, 0),
      flexible_energy_preserved: true,
      device_comparisons: [
        {
          device_id: "fleet_medium_ev_charger_01_x275",
          device_type: "ev_charger",
          enabled: true,
          interruptible: false,
          rated_power_kw: 2035,
          required_energy_kwh: 4070,
          original_schedule: evOrig,
          optimized_schedule: evOpt,
          original_start_step: 18,
          optimized_start_step: 2,
          start_shift_hours: -16,
          delivered_energy_kwh: 4070,
        },
        {
          device_id: "fleet_medium_water_heater_01_x200",
          device_type: "water_heater",
          enabled: true,
          interruptible: true,
          rated_power_kw: 900,
          required_energy_kwh: 1800,
          original_schedule: whOrig,
          optimized_schedule: whOpt,
          original_start_step: 17,
          optimized_start_step: 4,
          start_shift_hours: -13,
          delivered_energy_kwh: 1800,
        },
        {
          device_id: "fleet_medium_water_pump_01_x20",
          device_type: "water_pump",
          enabled: true,
          interruptible: false,
          rated_power_kw: 300,
          required_energy_kwh: 300,
          original_schedule: pumpSched,
          optimized_schedule: pumpSched,
          original_start_step: 1,
          optimized_start_step: 1,
          start_shift_hours: 0,
          delivered_energy_kwh: 300,
        },
      ],
      optimized_device_profiles: [],
    };

    const steps = buildShiftSteps(mockResult);
    expect(steps).toHaveLength(3);
    expect(steps[0]!.unitCount).toBe(275);
    expect(steps[2]!.changed).toBe(false);
    expect(steps[2]!.explanation).toContain("No change required.");

    const step0 = computeSimulationState(mockResult, steps, 0);
    expect(step0.isInitialState).toBe(true);
    expect(step0.currentTotalKw).toEqual(origTot);

    for (let k = 0; k <= steps.length; k += 1) {
      const sk = computeSimulationState(mockResult, steps, k);
      expect(sk.totalDailyEnergyKwh).toBeCloseTo(mockResult.original_total_kwh, 6);
      for (let h = 0; h < 24; h += 1) {
        expect(sk.currentTotalKw[h]).toBeCloseTo(bg[h]! + sk.currentFlexibleKw[h]!, 6);
      }
    }

    const stepFinal = computeSimulationState(mockResult, steps, steps.length);
    expect(stepFinal.isFinalState).toBe(true);
    expect(stepFinal.currentTotalKw).toEqual(optTot);

    // 24h playback at hour 18: before has 275 EV + 200 Heaters running & exceeds 352MW cap; after has 0 running
    const pb18 = computeHourlyPlaybackState(mockResult, 18);
    expect(pb18.before.exceedsCapacity).toBe(true);
    expect(pb18.after.exceedsCapacity).toBe(false);
    expect(pb18.before.categories.find((c) => c.category === "ev_charger")?.runningUnits).toBe(275);
    expect(pb18.after.categories.find((c) => c.category === "ev_charger")?.runningUnits).toBe(0);
  });
});
