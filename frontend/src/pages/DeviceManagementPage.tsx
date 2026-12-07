import { useCallback, useEffect, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { EmptyState, ErrorBanner, LoadingState } from "../components/StatePanel";
import { ProvenanceTag } from "../components/StatusBadge";
import { useAppState } from "../context/AppStateContext";
import type { DeviceResponse, DeviceType } from "../types/api";
import { formatKw, formatKwh, validateDeviceInput } from "../utils/formatting";

const DEVICE_TYPES: { value: DeviceType; label: string }[] = [
  { value: "ev_charger", label: "EV Charger" },
  { value: "washing_machine", label: "Washing Machine" },
  { value: "water_heater", label: "Water Heater" },
  { value: "water_pump", label: "Water Pump" },
];

const HOURS = Array.from({ length: 24 }, (_, i) => i);

function emptySchedule(): number[] {
  return Array.from({ length: 24 }, () => 0);
}

export function DeviceManagementPage() {
  const { client, activeDataset } = useAppState();
  const [devices, setDevices] = useState<DeviceResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);

  const [deviceId, setDeviceId] = useState("sim_ev_001");
  const [deviceType, setDeviceType] = useState<DeviceType>("ev_charger");
  const [ratedPowerKw, setRatedPowerKw] = useState("250");
  const [durationHours, setDurationHours] = useState("2");
  const [interruptible, setInterruptible] = useState(true);
  const [isOvernight, setIsOvernight] = useState(false);
  const [enabled, setEnabled] = useState(true);
  const [allowedIntervals, setAllowedIntervals] = useState<number[]>([0, 1, 2, 15, 16, 17]);
  const [originalSchedule, setOriginalSchedule] = useState<number[]>(() => {
    const s = emptySchedule();
    s[15] = 1;
    s[16] = 1;
    return s;
  });

  const loadDevices = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await client.listDevices({ dataset_id: activeDataset?.dataset_id, limit: 200 });
      setDevices(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load devices");
    } finally {
      setLoading(false);
    }
  }, [client, activeDataset?.dataset_id]);

  useEffect(() => {
    void loadDevices();
  }, [loadDevices]);

  const parsedPower = Number(ratedPowerKw);
  const parsedDur = Number(durationHours);
  const formErrors = validateDeviceInput({
    device_id: deviceId,
    rated_power_kw: parsedPower,
    required_duration_hours: parsedDur,
    allowed_intervals: allowedIntervals,
    interruptible,
    original_schedule: originalSchedule,
    enabled,
  });
  const hasValidationErrors = Object.keys(formErrors).length > 0;

  const toggleAllowedHour = (h: number) => {
    setAllowedIntervals((prev) =>
      prev.includes(h) ? prev.filter((x) => x !== h) : [...prev, h].sort((a, b) => a - b)
    );
  };

  const toggleScheduleHour = (h: number) => {
    setOriginalSchedule((prev) => prev.map((v, idx) => (idx === h ? (v === 1 ? 0 : 1) : v)));
  };

  const startEdit = (dev: DeviceResponse) => {
    setEditingId(dev.device_id);
    setDeviceId(dev.device_id);
    setDeviceType(dev.device_type);
    setRatedPowerKw(String(dev.rated_power_kw));
    setDurationHours(String(dev.required_duration_hours));
    setInterruptible(dev.interruptible);
    setIsOvernight(dev.is_overnight_window);
    setEnabled(dev.enabled);
    setAllowedIntervals([...dev.allowed_intervals]);
    setOriginalSchedule([...dev.original_schedule]);
  };

  const resetForm = () => {
    setEditingId(null);
    setDeviceId(`sim_ev_${String(devices.length + 1).padStart(3, "0")}`);
    setDeviceType("ev_charger");
    setRatedPowerKw("250");
    setDurationHours("2");
    setInterruptible(true);
    setIsOvernight(false);
    setEnabled(true);
    setAllowedIntervals([0, 1, 2, 15, 16, 17]);
    const s = emptySchedule();
    s[15] = 1;
    s[16] = 1;
    setOriginalSchedule(s);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (hasValidationErrors) return;

    setSaving(true);
    setError(null);
    try {
      if (editingId) {
        await client.updateDevice(editingId, {
          device_type: deviceType,
          rated_power_kw: parsedPower,
          required_duration_hours: parsedDur,
          allowed_intervals: allowedIntervals,
          interruptible,
          is_overnight_window: isOvernight,
          original_schedule: originalSchedule,
          enabled,
        });
      } else {
        await client.createDevice({
          device_id: deviceId.trim(),
          dataset_id: activeDataset?.dataset_id,
          device_type: deviceType,
          rated_power_kw: parsedPower,
          required_duration_hours: parsedDur,
          allowed_intervals: allowedIntervals,
          interruptible,
          is_overnight_window: isOvernight,
          original_schedule: originalSchedule,
          enabled,
        });
      }
      resetForm();
      await loadDevices();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save device");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleEnabled = async (dev: DeviceResponse) => {
    setError(null);
    try {
      let nextSched = [...dev.original_schedule];
      const nextEnabled = !dev.enabled;
      if (!nextEnabled) {
        nextSched = emptySchedule();
      } else {
        nextSched = emptySchedule();
        for (const step of dev.allowed_intervals.slice(0, dev.required_duration_hours)) {
          nextSched[step] = 1;
        }
      }
      await client.updateDevice(dev.device_id, {
        enabled: nextEnabled,
        original_schedule: nextSched,
      });
      await loadDevices();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to toggle device status");
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await client.deleteDevice(id);
      if (editingId === id) resetForm();
      await loadDevices();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete device");
    }
  };

  const expectedKwh =
    Number.isFinite(parsedPower) && Number.isFinite(parsedDur) && parsedPower > 0 && parsedDur > 0
      ? parsedPower * parsedDur
      : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Flexible Device Management</h2>
          <p className="text-sm text-slate-600">
            Configure simulated flexible electrical assets under constant hourly power assumptions
            and validate availability, deadline, energy, and continuity constraints.
          </p>
        </div>
        <ProvenanceTag kind="simulated" />
      </div>

      {error && <ErrorBanner title="Device operation failed" message={error} />}

      <form
        onSubmit={handleSubmit}
        className="space-y-4 rounded-lg border border-slate-200 bg-white p-5 shadow-sm"
      >
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-900">
            {editingId ? `Edit Device: ${editingId}` : "Register Simulated Flexible Device"}
          </h3>
          {editingId && (
            <button
              type="button"
              onClick={resetForm}
              className="text-xs font-semibold text-sky-700 hover:underline"
            >
              Cancel Edit
            </button>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label htmlFor="dev-id-input" className="block text-xs font-semibold text-slate-700">
              Device ID
            </label>
            <input
              id="dev-id-input"
              type="text"
              disabled={editingId !== null}
              value={deviceId}
              onChange={(e) => setDeviceId(e.target.value)}
              aria-invalid={Boolean(formErrors.device_id)}
              aria-describedby={formErrors.device_id ? "dev-id-err" : undefined}
              className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm disabled:bg-slate-100"
            />
            {formErrors.device_id && (
              <p id="dev-id-err" role="alert" className="mt-1 text-xs text-rose-700">
                {formErrors.device_id}
              </p>
            )}
          </div>

          <div>
            <label htmlFor="dev-type-select" className="block text-xs font-semibold text-slate-700">
              Device Type
            </label>
            <select
              id="dev-type-select"
              value={deviceType}
              onChange={(e) => setDeviceType(e.target.value as DeviceType)}
              className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              {DEVICE_TYPES.map((dt) => (
                <option key={dt.value} value={dt.value}>
                  {dt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="dev-power-input" className="block text-xs font-semibold text-slate-700">
              Rated Power (kW)
            </label>
            <input
              id="dev-power-input"
              type="number"
              step="any"
              value={ratedPowerKw}
              onChange={(e) => setRatedPowerKw(e.target.value)}
              aria-invalid={Boolean(formErrors.rated_power_kw)}
              className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
            />
            {formErrors.rated_power_kw && (
              <p role="alert" className="mt-1 text-xs text-rose-700">
                {formErrors.rated_power_kw}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="dev-duration-input"
              className="block text-xs font-semibold text-slate-700"
            >
              Required Duration (hours)
            </label>
            <input
              id="dev-duration-input"
              type="number"
              min="1"
              max="24"
              value={durationHours}
              onChange={(e) => setDurationHours(e.target.value)}
              aria-invalid={Boolean(formErrors.required_duration_hours)}
              className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
            />
            <p className="mt-1 text-[11px] text-slate-500">
              Required Energy: {formatKwh(expectedKwh)}
            </p>
            {formErrors.required_duration_hours && (
              <p role="alert" className="mt-1 text-xs text-rose-700">
                {formErrors.required_duration_hours}
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap gap-6 text-xs font-medium text-slate-800">
          <label className="inline-flex items-center gap-2">
            <input
              type="checkbox"
              checked={interruptible}
              onChange={(e) => setInterruptible(e.target.checked)}
            />
            Interruptible Operation (unchecked requires contiguous run)
          </label>
          <label className="inline-flex items-center gap-2">
            <input
              type="checkbox"
              checked={isOvernight}
              onChange={(e) => setIsOvernight(e.target.checked)}
            />
            Overnight Operating Window
          </label>
          <label className="inline-flex items-center gap-2">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
            Device Enabled
          </label>
        </div>

        <div>
          <p className="text-xs font-semibold text-slate-700">Allowed Operating Hours (0–23)</p>
          <div className="mt-1.5 grid grid-cols-12 gap-1 sm:grid-cols-24">
            {HOURS.map((h) => {
              const active = allowedIntervals.includes(h);
              return (
                <button
                  key={`allow-${h}`}
                  type="button"
                  aria-pressed={active}
                  aria-label={`Allow hour ${h}`}
                  onClick={() => toggleAllowedHour(h)}
                  className={`rounded border py-1 text-[11px] font-semibold ${
                    active
                      ? "border-sky-600 bg-sky-600 text-white"
                      : "border-slate-300 bg-slate-50 text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  {h}
                </button>
              );
            })}
          </div>
          {formErrors.allowed_intervals && (
            <p role="alert" className="mt-1 text-xs text-rose-700">
              {formErrors.allowed_intervals}
            </p>
          )}
        </div>

        <div>
          <p className="text-xs font-semibold text-slate-700">Original Baseline Schedule (0–23)</p>
          <div className="mt-1.5 grid grid-cols-12 gap-1 sm:grid-cols-24">
            {HOURS.map((h) => {
              const on = originalSchedule[h] === 1;
              return (
                <button
                  key={`orig-${h}`}
                  type="button"
                  aria-pressed={on}
                  aria-label={`Schedule hour ${h}`}
                  onClick={() => toggleScheduleHour(h)}
                  className={`rounded border py-1 text-[11px] font-semibold ${
                    on
                      ? "border-emerald-700 bg-emerald-600 text-white"
                      : "border-slate-300 bg-slate-50 text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  {h}
                </button>
              );
            })}
          </div>
          {formErrors.original_schedule && (
            <p role="alert" className="mt-1 text-xs text-rose-700">
              {formErrors.original_schedule}
            </p>
          )}
        </div>

        <button
          type="submit"
          disabled={hasValidationErrors || saving}
          className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          {saving ? "Saving..." : editingId ? "Update Device" : "Add Simulated Device"}
        </button>
      </form>

      {loading ? (
        <LoadingState label="Loading registered simulated devices..." />
      ) : devices.length === 0 ? (
        <EmptyState
          title="No custom registered devices"
          description="Use the form above to register custom flexible loads for optimization, or run MILP with built-in Low/Medium/High scenario presets."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-left font-semibold text-slate-700">
              <tr>
                <th className="px-3 py-2.5">Device ID</th>
                <th className="px-3 py-2.5">Type</th>
                <th className="px-3 py-2.5">Power / Energy</th>
                <th className="px-3 py-2.5">Window</th>
                <th className="px-3 py-2.5">Continuity</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {devices.map((dev) => (
                <tr key={dev.device_id}>
                  <td className="px-3 py-2 font-mono font-medium text-slate-900">
                    {dev.device_id}
                  </td>
                  <td className="px-3 py-2">{dev.device_type}</td>
                  <td className="px-3 py-2">
                    {formatKw(dev.rated_power_kw)} / {formatKwh(dev.required_energy_kwh)} (
                    {dev.required_duration_hours}h)
                  </td>
                  <td className="px-3 py-2">
                    [{dev.earliest_step}, {dev.deadline_step})
                  </td>
                  <td className="px-3 py-2">
                    {dev.interruptible ? "Interruptible" : "Contiguous Only"}
                  </td>
                  <td className="px-3 py-2">
                    <button
                      type="button"
                      onClick={() => void handleToggleEnabled(dev)}
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                        dev.enabled
                          ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                          : "border-slate-300 bg-slate-100 text-slate-700"
                      }`}
                    >
                      {dev.enabled ? "ENABLED" : "DISABLED"}
                    </button>
                  </td>
                  <td className="px-3 py-2 text-right">
                    <div className="inline-flex items-center gap-2">
                      <button
                        type="button"
                        aria-label={`Edit ${dev.device_id}`}
                        onClick={() => startEdit(dev)}
                        className="rounded p-1 text-slate-600 hover:bg-slate-100"
                      >
                        <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete ${dev.device_id}`}
                        onClick={() => void handleDelete(dev.device_id)}
                        className="rounded p-1 text-rose-700 hover:bg-rose-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
