import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Cpu, Gauge, Radio, Search, X, Zap } from "lucide-react";
import {
  finalApi,
  type FinalFlatProfileResponse,
  type LiveMonitoringSnapshot,
  type VirtualMeterReading,
} from "../../api/finalClient";
import { DigitalSmartMeter } from "../../components/final/DigitalSmartMeter";
import { FlatProfilePanel } from "../../components/final/FlatProfilePanel";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";
import {
  Card,
  INPUT_CLS,
  KpiCard,
  PageHeader,
  PrimaryButton,
  SecondaryButton,
} from "../../components/ui/DesignSystem";
import { useGlobalDate } from "../../context/GlobalDateContext";

export function VirtualMeterRoomPage() {
  const { selectedDate } = useGlobalDate();
  const [snap, setSnap] = useState<LiveMonitoringSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [floorFilter, setFloorFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [surgeOnly, setSurgeOnly] = useState(false);

  const [inspectedMeter, setInspectedMeter] = useState<VirtualMeterReading | null>(null);
  const [fullProfile, setFullProfile] = useState<FinalFlatProfileResponse | null>(null);
  const [profileLoading, setProfileLoading] = useState(false);

  useEffect(() => {
    void finalApi.setLiveContext(selectedDate, 19).then(setSnap).catch(() => {});
  }, [selectedDate]);

  useEffect(() => {
    let active = true;
    void finalApi
      .getLiveSnapshot()
      .then((s) => {
        if (active) setSnap(s);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load meter room.");
      });

    const ws = new WebSocket(finalApi.liveWsUrl());
    ws.onmessage = (ev) => {
      if (!active) return;
      try {
        const next = JSON.parse(ev.data) as LiveMonitoringSnapshot;
        setSnap(next);
        setError(null);
      } catch {
        /* ignore */
      }
    };
    return () => {
      active = false;
      ws.close();
    };
  }, []);

  const recFlatIds = useMemo(() => {
    const ids = new Set<string>();
    for (const r of snap?.latest_recommendations ?? []) {
      ids.add(r.flat_id);
    }
    return ids;
  }, [snap?.latest_recommendations]);

  const floorsGrouped = useMemo(() => {
    const meters = snap?.meters ?? [];
    const q = search.trim().toLowerCase();
    const byFloor = new Map<number, VirtualMeterReading[]>();
    for (const m of meters) {
      if (floorFilter !== "ALL" && m.floor_number !== Number(floorFilter)) continue;
      if (surgeOnly && !m.is_surge_contributor) continue;
      if (
        q &&
        !m.flat_number.toLowerCase().includes(q) &&
        !m.meter_id.toLowerCase().includes(q)
      ) {
        continue;
      }
      const list = byFloor.get(m.floor_number) ?? [];
      list.push(m);
      byFloor.set(m.floor_number, list);
    }
    return Array.from(byFloor.entries())
      .sort((a, b) => b[0] - a[0])
      .map(([fl, items]) => ({
        floor: fl,
        meters: items.sort((a, b) => Number(a.flat_number) - Number(b.flat_number)),
      }));
  }, [snap?.meters, floorFilter, search, surgeOnly]);

  const liveInspected = useMemo(() => {
    if (!inspectedMeter) return null;
    const latest = snap?.meters?.find((m) => m.flat_id === inspectedMeter.flat_id);
    return latest ? { ...inspectedMeter, ...latest } : inspectedMeter;
  }, [inspectedMeter, snap?.meters]);

  const openMeterModal = async (meter: VirtualMeterReading) => {
    setInspectedMeter(meter);
    try {
      const detail = await finalApi.getLiveMeterDetail(meter.flat_id);
      setInspectedMeter(detail);
    } catch {
      /* keep basic telemetry */
    }
  };

  const openCompleteFlatProfile = async (flatId: string) => {
    setProfileLoading(true);
    try {
      const prof = await finalApi.getFlatProfile(flatId, selectedDate, 19);
      setFullProfile(prof);
      setInspectedMeter(null);
      window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load flat profile.");
    } finally {
      setProfileLoading(false);
    }
  };

  if (profileLoading) {
    return <LoadingState label="Loading complete individual flat profile..." />;
  }

  if (fullProfile) {
    return (
      <div className="space-y-6">
        <SecondaryButton onClick={() => setFullProfile(null)}>
          <ArrowLeft className="h-[18px] w-[18px]" />
          Back to Virtual Smart Meter Room
        </SecondaryButton>
        <FlatProfilePanel profile={fullProfile} />
      </div>
    );
  }

  if (!snap && !error) {
    return <LoadingState label="Connecting 200 Virtual Smart Meters across 20 floors..." />;
  }

  const visibleCount = floorsGrouped.reduce((acc, g) => acc + g.meters.length, 0);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Virtual Smart Meter Room"
        subtitle="200 simulated digital smart electricity meters across 20 floors (10 meters per floor), synchronized every 2 seconds."
        actions={
          <span className="inline-flex h-9 items-center gap-2 rounded-lg border border-[#E2E8F0] bg-white px-3 text-[12px] font-medium text-[#475569]">
            <Radio
              className={`h-3.5 w-3.5 ${snap?.running ? "animate-pulse text-[#059669]" : "text-[#94A3B8]"}`}
            />
            <span>
              {snap?.running ? "Live 2s WebSocket" : "Snapshot"} ·{" "}
              {snap?.transport_mode === "kafka" ? "Apache Kafka" : "Stream Buffer"}
            </span>
          </span>
        }
      />

      {error && <ErrorBanner title="Virtual Smart Meter Room" message={error} />}

      {snap && (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Total Building Demand"
              value={`${snap.current_kw.toFixed(2)} kW`}
              subtext={`Exact sum of all ${snap.active_meters} virtual meters`}
              icon={Zap}
            />
            <KpiCard
              label="Active Virtual Meters"
              value={`${snap.active_meters} / 200`}
              subtext="20 Floors × 10 Meters per Floor"
              icon={Cpu}
            />
            <KpiCard
              label="Predicted Baseline"
              value={`${snap.predicted_kw.toFixed(2)} kW`}
              subtext={`Diff: ${snap.diff_kw > 0 ? "+" : ""}${snap.diff_kw.toFixed(2)} kW (${snap.diff_pct.toFixed(1)}%)`}
              icon={Gauge}
              tone={snap.is_unexpected_surge ? "warning" : "default"}
            />
            <KpiCard
              label="Meter Room Clock"
              value={snap.monitoring_time}
              subtext={snap.optimization_status}
              icon={Radio}
            />
          </div>

          <Card>
            <div className="flex flex-wrap items-center gap-3">
              <div className="relative min-w-[220px] flex-1">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#94A3B8]" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search by Flat Number (e.g. 305) or Meter ID (e.g. MTR_305)..."
                  className={`${INPUT_CLS} pl-9`}
                />
              </div>
              <select
                aria-label="Filter by floor"
                value={floorFilter}
                onChange={(e) => setFloorFilter(e.target.value)}
                className={`${INPUT_CLS} !w-44`}
              >
                <option value="ALL">All 20 Floors (200 Meters)</option>
                {Array.from({ length: 20 }, (_, i) => 20 - i).map((fl) => (
                  <option key={fl} value={String(fl)}>
                    Floor {fl} ({fl}01–{fl}10)
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => setSurgeOnly((prev) => !prev)}
                className={`h-10 rounded-lg border px-3 text-[12.5px] font-medium transition-colors ${
                  surgeOnly
                    ? "border-[#DC2626] bg-[#FEF2F2] text-[#DC2626]"
                    : "border-[#E2E8F0] bg-white text-[#475569] hover:bg-[#F8FAFC]"
                }`}
              >
                Surge Contributors Only
              </button>
              <span className="text-[12px] font-medium text-[#64748B]">
                Showing {visibleCount} meters
              </span>
            </div>
          </Card>

          {liveInspected && (
            <Card className="!border-[#0A3D6B] !bg-[#F8FAFC]">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[#0A3D6B]">
                    Virtual Smart Meter Inspection · {liveInspected.meter_id}
                  </span>
                  <h3 className="text-[16px] font-bold text-[#0F172A]">
                    Flat {liveInspected.flat_number} (Floor {liveInspected.floor_number})
                  </h3>
                </div>
                <div className="flex items-center gap-2">
                  <PrimaryButton
                    onClick={() => void openCompleteFlatProfile(liveInspected.flat_id)}
                    className="!h-9 !px-3.5 !text-[12.5px]"
                  >
                    Open Complete Flat Profile
                  </PrimaryButton>
                  <button
                    type="button"
                    onClick={() => setInspectedMeter(null)}
                    className="rounded p-1.5 text-[#64748B] hover:bg-[#E2E8F0]"
                    aria-label="Close meter inspection"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3 text-[12.5px] sm:grid-cols-3 lg:grid-cols-6">
                <div className="rounded-lg border border-[#E2E8F0] bg-white p-2.5">
                  <div className="text-[11px] text-[#64748B]">Active Power</div>
                  <div className="font-mono text-[15px] font-bold text-[#0F172A]">
                    {liveInspected.power_kw.toFixed(2)} kW
                  </div>
                </div>
                <div className="rounded-lg border border-[#E2E8F0] bg-white p-2.5">
                  <div className="text-[11px] text-[#64748B]">Cumulative Energy</div>
                  <div className="font-mono text-[15px] font-bold text-[#0A3D6B]">
                    {liveInspected.cumulative_kwh.toFixed(3)} kWh
                  </div>
                </div>
                <div className="rounded-lg border border-[#E2E8F0] bg-white p-2.5">
                  <div className="text-[11px] text-[#64748B]">Voltage</div>
                  <div className="font-mono text-[15px] font-bold text-[#0F172A]">
                    {liveInspected.voltage_v.toFixed(1)} V
                  </div>
                </div>
                <div className="rounded-lg border border-[#E2E8F0] bg-white p-2.5">
                  <div className="text-[11px] text-[#64748B]">Current</div>
                  <div className="font-mono text-[15px] font-bold text-[#0F172A]">
                    {liveInspected.current_a.toFixed(2)} A
                  </div>
                </div>
                <div className="rounded-lg border border-[#E2E8F0] bg-white p-2.5">
                  <div className="text-[11px] text-[#64748B]">Frequency</div>
                  <div className="font-mono text-[15px] font-bold text-[#0F172A]">
                    {liveInspected.frequency_hz.toFixed(2)} Hz
                  </div>
                </div>
                <div className="rounded-lg border border-[#E2E8F0] bg-white p-2.5">
                  <div className="text-[11px] text-[#64748B]">Power Factor</div>
                  <div className="font-mono text-[15px] font-bold text-[#0F172A]">
                    {liveInspected.power_factor.toFixed(2)}
                  </div>
                </div>
              </div>
              {liveInspected.appliance_states && liveInspected.appliance_states.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {liveInspected.appliance_states.map((ap) => (
                    <span
                      key={ap.device_id}
                      className={`rounded-md border px-2 py-1 text-[11px] font-medium ${
                        ap.active
                          ? "border-[#BAE6FD] bg-[#E0F2FE] text-[#075985]"
                          : "border-[#E2E8F0] bg-white text-[#64748B]"
                      }`}
                    >
                      {ap.appliance_name} ({ap.rated_power_kw} kW) · {ap.status}
                    </span>
                  ))}
                </div>
              )}
            </Card>
          )}

          {/* 20 Floors × 10 Realistic Digital Smart Meters per Floor */}
          <div className="space-y-4">
            {floorsGrouped.map((grp) => (
              <Card key={grp.floor} className="!p-4">
                <div className="mb-3 flex items-center justify-between border-b border-[#E2E8F0] pb-2">
                  <span className="text-[13.5px] font-bold text-[#0F172A]">
                    Floor {grp.floor} Meter Bank
                  </span>
                  <span className="font-mono text-[12px] text-[#64748B]">
                    {grp.meters.length} meters ·{" "}
                    {grp.meters.reduce((s, m) => s + m.power_kw, 0).toFixed(2)} kW
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-5 lg:grid-cols-10">
                  {grp.meters.map((m) => (
                    <DigitalSmartMeter
                      key={m.meter_id}
                      meter={m}
                      hasRecommendation={recFlatIds.has(m.flat_id)}
                      onClick={() => void openMeterModal(m)}
                    />
                  ))}
                </div>
              </Card>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
