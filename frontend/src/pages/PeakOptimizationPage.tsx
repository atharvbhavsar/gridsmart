import { useCallback, useEffect, useRef, useState } from "react";
import { EmptyState, ErrorBanner, LoadingState } from "../components/StatePanel";
import { PageHeader } from "../components/ui/DesignSystem";
import { DailyPlaybackSimulator } from "../components/optimization/DailyPlaybackSimulator";
import { DemandComparisonChart } from "../components/optimization/DemandComparisonChart";
import { DeviceRecommendationsSection } from "../components/optimization/DeviceRecommendationsSection";
import { OptimizationControlsCard } from "../components/optimization/OptimizationControlsCard";
import { OptimizationResultsSection } from "../components/optimization/OptimizationResultsSection";
import { OptimizationSimulation } from "../components/optimization/OptimizationSimulation";
import { useAppState } from "../context/AppStateContext";
import type { DeviceResponse, DeviceType, FleetMode, ScenarioLevel } from "../types/api";
import { validateDeviceInput } from "../utils/formatting";

function buildRange(start: number, end: number): number[] {
  const out: number[] = [];
  for (let h = 0; h < 24; h += 1) {
    if (start <= end) {
      if (h >= start && h <= end) out.push(h);
    } else if (h >= start || h <= end) {
      out.push(h);
    }
  }
  return out;
}

export function PeakOptimizationPage({
  onNavigate,
}: {
  onNavigate: (tab: string) => void;
}) {
  const {
    client,
    activeDataset,
    activeForecast,
    activeOptimization,
    presentationMode,
    setActiveForecastClean,
    setActiveOptimization,
  } = useAppState();

  const [scenarioLevel, setScenarioLevel] = useState<ScenarioLevel>("medium");
  const [useCustomShare, setUseCustomShare] = useState(false);
  const [customSharePct, setCustomSharePct] = useState<string>("12");
  const [useReferenceSmallSim, setUseReferenceSmallSim] = useState(false);
  const [useCustomDevices, setUseCustomDevices] = useState(false);
  const [hardCapacityKw, setHardCapacityKw] = useState<string>("");

  const [running, setRunning] = useState(false);
  const [optError, setOptError] = useState<string | null>(null);

  // Registered custom devices (loaded when custom device mode is checked)
  const [devices, setDevices] = useState<DeviceResponse[]>([]);
  const [devicesLoading, setDevicesLoading] = useState(false);
  const [deviceError, setDeviceError] = useState<string | null>(null);
  const [newDeviceId, setNewDeviceId] = useState("custom_ev_fleet_1");
  const [newDeviceType, setNewDeviceType] = useState<DeviceType>("ev_charger");
  const [newRatedKw, setNewRatedKw] = useState("15000");
  const [newDurationHrs, setNewDurationHrs] = useState("3");
  const [newAllowedStart, setNewAllowedStart] = useState("0");
  const [newAllowedEnd, setNewAllowedEnd] = useState("23");
  const [newOrigStart, setNewOrigStart] = useState("18");
  const [newInterruptible, setNewInterruptible] = useState(false);
  const [formValidationError, setFormValidationError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const loadDevices = useCallback(async () => {
    setDevicesLoading(true);
    setDeviceError(null);
    try {
      const res = await client.listDevices({ limit: 100, offset: 0 });
      setDevices(res.items);
    } catch (err) {
      setDeviceError(err instanceof Error ? err.message : "Failed to load registered devices.");
    } finally {
      setDevicesLoading(false);
    }
  }, [client]);

  useEffect(() => {
    if (useCustomDevices) {
      void loadDevices();
    }
  }, [useCustomDevices, loadDevices]);

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  const handleGenerateDefaultForecast = async () => {
    if (!activeDataset) return;
    setRunning(true);
    setOptError(null);
    try {
      const forecast = await client.createForecast({
        forecast_origin: "2014-07-24T00:00:00",
        dataset_id: activeDataset.dataset_id,
        execution_mode: "historical_replay",
      });
      setActiveForecastClean(forecast);
    } catch (err) {
      setOptError(err instanceof Error ? err.message : "Unable to generate forecast.");
    } finally {
      setRunning(false);
    }
  };

  const handleRunOptimization = async () => {
    if (!activeForecast) return;
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setRunning(true);
    setOptError(null);

    const parsedCap = hardCapacityKw.trim() ? Number(hardCapacityKw) : null;
    if (hardCapacityKw.trim() && (!Number.isFinite(parsedCap) || (parsedCap ?? 0) <= 0)) {
      setOptError("Hard capacity limit must be a positive number in kW.");
      setRunning(false);
      return;
    }

    const fleetMode: FleetMode = useReferenceSmallSim ? "reference" : "community_fleets";
    const parsedShare =
      !useReferenceSmallSim && !useCustomDevices && useCustomShare
        ? Number(customSharePct)
        : null;
    if (
      parsedShare !== null &&
      (!Number.isFinite(parsedShare) || parsedShare <= 0 || parsedShare > 60)
    ) {
      setOptError("Custom flexible share must be between 0.1% and 60%.");
      setRunning(false);
      return;
    }

    try {
      const result = await client.createOptimizationRun(
        {
          forecast_run_id: activeForecast.run_id,
          scenario_level: scenarioLevel,
          use_registered_devices: useCustomDevices,
          fleet_mode: fleetMode,
          target_flex_share_pct: parsedShare,
          hard_capacity_kw: parsedCap,
        },
        ctrl.signal
      );
      if (!ctrl.signal.aborted) {
        setActiveOptimization(result);
      }
    } catch (err) {
      if (!ctrl.signal.aborted) {
        setOptError(err instanceof Error ? err.message : "Optimization solver request failed.");
      }
    } finally {
      if (!ctrl.signal.aborted) {
        setRunning(false);
      }
    }
  };

  const handleCreateCustomDevice = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormValidationError(null);
    const rated = Number(newRatedKw);
    const dur = Number(newDurationHrs);
    const allowedStart = Number(newAllowedStart);
    const allowedEnd = Number(newAllowedEnd);
    const origStart = Number(newOrigStart);

    const allowedIntervals = buildRange(allowedStart, allowedEnd);
    const origSchedule = Array.from({ length: 24 }, () => 0);
    for (let i = 0; i < dur; i += 1) {
      origSchedule[(origStart + i) % 24] = 1;
    }

    const errors = validateDeviceInput({
      device_id: newDeviceId,
      rated_power_kw: rated,
      required_duration_hours: dur,
      allowed_intervals: allowedIntervals,
      interruptible: newInterruptible,
      original_schedule: origSchedule,
      enabled: true,
    });
    const firstErr = Object.values(errors)[0];
    if (firstErr) {
      setFormValidationError(firstErr);
      return;
    }

    try {
      await client.createDevice({
        device_id: newDeviceId.trim(),
        dataset_id: activeDataset?.dataset_id,
        device_type: newDeviceType,
        rated_power_kw: rated,
        required_duration_hours: dur,
        allowed_intervals: allowedIntervals,
        interruptible: newInterruptible,
        is_overnight_window: allowedStart > allowedEnd,
        original_schedule: origSchedule,
        enabled: true,
      });
      setNewDeviceId(`custom_device_${devices.length + 2}`);
      await loadDevices();
    } catch (err) {
      setFormValidationError(err instanceof Error ? err.message : "Failed to add custom device.");
    }
  };

  const handleToggleDevice = async (device: DeviceResponse) => {
    const nextEnabled = !device.enabled;
    const origSchedule = nextEnabled
      ? Array.from({ length: 24 }, (_, h) =>
          device.allowed_intervals.slice(0, device.required_duration_hours).includes(h) ? 1 : 0
        )
      : Array.from({ length: 24 }, () => 0);
    try {
      await client.updateDevice(device.device_id, {
        enabled: nextEnabled,
        original_schedule: origSchedule,
      });
      await loadDevices();
    } catch (err) {
      setDeviceError(err instanceof Error ? err.message : "Failed to update device.");
    }
  };

  const handleDeleteDevice = async (deviceId: string) => {
    try {
      await client.deleteDevice(deviceId);
      await loadDevices();
    } catch (err) {
      setDeviceError(err instanceof Error ? err.message : "Failed to delete device.");
    }
  };

  const hasValidSolution =
    Boolean(activeOptimization) &&
    activeOptimization!.is_valid_schedule &&
    activeOptimization!.optimized_peak_kw !== null &&
    activeOptimization!.status !== "infeasible" &&
    activeOptimization!.status !== "unbounded" &&
    activeOptimization!.status !== "error";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Peak Load Optimization"
        subtitle="Reschedule flexible electrical loads to lower peak demand while fulfilling all energy and operational constraints."
      />

      {/* Section 1: Optimization Controls */}
      <OptimizationControlsCard
        activeForecast={activeForecast}
        presentationMode={presentationMode}
        scenarioLevel={scenarioLevel}
        onSelectScenarioLevel={setScenarioLevel}
        useCustomShare={useCustomShare}
        onToggleCustomShare={setUseCustomShare}
        customSharePct={customSharePct}
        onChangeCustomSharePct={setCustomSharePct}
        useReferenceSmallSim={useReferenceSmallSim}
        onToggleReferenceSmallSim={setUseReferenceSmallSim}
        useCustomDevices={useCustomDevices}
        onToggleCustomDevices={setUseCustomDevices}
        hardCapacityKw={hardCapacityKw}
        onChangeHardCapacityKw={setHardCapacityKw}
        running={running}
        hasDataset={Boolean(activeDataset)}
        onGenerateDefaultForecast={() => void handleGenerateDefaultForecast()}
        onNavigateToForecasting={() => onNavigate("forecasting")}
        onRunOptimization={() => void handleRunOptimization()}
        devices={devices}
        devicesLoading={devicesLoading}
        deviceError={deviceError}
        formValidationError={formValidationError}
        newDeviceId={newDeviceId}
        onChangeNewDeviceId={setNewDeviceId}
        newDeviceType={newDeviceType}
        onChangeNewDeviceType={setNewDeviceType}
        newRatedKw={newRatedKw}
        onChangeNewRatedKw={setNewRatedKw}
        newDurationHrs={newDurationHrs}
        onChangeNewDurationHrs={setNewDurationHrs}
        newAllowedStart={newAllowedStart}
        onChangeNewAllowedStart={setNewAllowedStart}
        newAllowedEnd={newAllowedEnd}
        onChangeNewAllowedEnd={setNewAllowedEnd}
        newOrigStart={newOrigStart}
        onChangeNewOrigStart={setNewOrigStart}
        newInterruptible={newInterruptible}
        onChangeNewInterruptible={setNewInterruptible}
        onCreateCustomDevice={(e) => void handleCreateCustomDevice(e)}
        onToggleDeviceEnabled={(d) => void handleToggleDevice(d)}
        onDeleteDevice={(id) => void handleDeleteDevice(id)}
      />

      {optError && <ErrorBanner title="Optimization failed" message={optError} />}

      {running && <LoadingState label="Running PuLP + HiGHS MILP optimizer..." />}

      {!activeOptimization && !running && (
        <EmptyState
          title="Ready to optimize peak demand"
          description="Select Low (5%), Medium (10%), or High (18%) flexible usage above and click Optimize Peak Demand."
        />
      )}

      {/* Section 2: Optimization Results */}
      {activeOptimization && !running && (
        <OptimizationResultsSection result={activeOptimization} />
      )}

      {/* Section 3, Animated Simulation, 24h Playback, & Grouped Device Recommendations */}
      {activeOptimization && !running && hasValidSolution && (
        <>
          <OptimizationSimulation result={activeOptimization} />
          <DailyPlaybackSimulator result={activeOptimization} />
          <DemandComparisonChart result={activeOptimization} />
          <DeviceRecommendationsSection result={activeOptimization} />
        </>
      )}
    </div>
  );
}
