import { useEffect, useState } from "react";
import { Building2, Cpu, Gauge, Home, IndianRupee, ShieldCheck, Zap } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { societyApi, type SocietyOverviewResponse } from "../../api/societyClient";
import { Card, KpiCard, PageHeader, SectionHeader } from "../../components/ui/DesignSystem";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";

export function SocietyOverviewPage({ onNavigate }: { onNavigate: (tab: string) => void }) {
  const [data, setData] = useState<SocietyOverviewResponse | null>(null);
  const [selectedBuilding, setSelectedBuilding] = useState<string>("ALL");
  const [selectedDate, setSelectedDate] = useState<string>("2026-05-15");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async (dateStr?: string) => {
    setLoading(true);
    setError(null);
    try {
      const res = await societyApi.getOverview(dateStr);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load society overview.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(selectedDate);
  }, [selectedDate]);

  if (loading && !data) return <LoadingState label="Loading GreenView Residency overview..." />;
  if (error && !data) {
    return (
      <ErrorBanner
        title="Society demonstration data unavailable"
        message={error}
        onRetry={() => void load(selectedDate)}
      />
    );
  }
  if (!data) return null;

  const activeBld = data.buildings.find((b) => b.building_id === selectedBuilding) ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        title={`${data.society_name} — Society Overview`}
        subtitle="200-flat smart residential society simulation with building-level metering, flexible appliances, and MILP peak & tariff optimization."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-md border border-[#BFDBFE] bg-[#EFF6FF] px-2.5 py-1 text-[12px] font-medium text-[#1D4ED8]">
              Synthetic Demonstration Simulation
            </span>
            <input
              type="date"
              value={selectedDate}
              min="2024-01-01"
              max="2026-05-31"
              onChange={(e) => setSelectedDate(e.target.value)}
              className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1 text-[13px] text-[#0F172A]"
            />
          </div>
        }
      />

      <div className="rounded-lg border border-[#E2E8F0] bg-[#EFF6FF] px-4 py-2.5 text-[13px] text-[#1E40AF]">
        <strong>Simulation Notice:</strong> {data.disclaimer}
      </div>

      {/* Top KPI Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Residential Topology"
          value={`${data.total_buildings} Buildings · ${data.total_flats} Flats`}
          subtext={`${data.connected_meters} connected meters (200 flat + 4 common)`}
          icon={Home}
        />
        <KpiCard
          label="Registered Appliances"
          value={data.total_appliances.toLocaleString()}
          subtext={`${data.flexible_appliances} flexible controllable appliances`}
          icon={Cpu}
        />
        <KpiCard
          label={`Daily Demand (${data.active_date})`}
          value={`${data.daily_consumption_kwh.toLocaleString()} kWh`}
          subtext={`Peak: ${data.peak_demand_kw.toFixed(1)} kW / ${data.configured_grid_capacity_kw} kW grid limit`}
          icon={Zap}
        />
        <KpiCard
          label="Optimization Participation"
          value={`${data.optimization_participation_flats} / ${data.total_flats} Flats`}
          subtext={
            data.latest_cost_savings_inr !== null
              ? `Latest run saved INR ${data.latest_cost_savings_inr.toFixed(2)}`
              : `${data.optimization_participation_pct}% opted into flexible scheduling`
          }
          icon={data.latest_cost_savings_inr !== null ? IndianRupee : ShieldCheck}
          tone="success"
        />
      </div>

      {/* Building Selector Cards */}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SectionHeader
            title="Building-Wise Electricity Summary (A, B, C, D)"
            subtitle="Select a building to inspect its flats, common-area load, and capacity utilization."
          />
          {selectedBuilding !== "ALL" && (
            <button
              type="button"
              onClick={() => setSelectedBuilding("ALL")}
              className="rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[12px] font-medium text-[#334155] hover:bg-[#F8FAFC]"
            >
              Show All Buildings
            </button>
          )}
        </div>
        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {data.buildings.map((b) => {
            const isSelected = selectedBuilding === b.building_id;
            return (
              <button
                key={b.building_id}
                type="button"
                onClick={() =>
                  setSelectedBuilding((prev) =>
                    prev === b.building_id ? "ALL" : b.building_id
                  )
                }
                className={`rounded-lg border p-4 text-left transition-colors ${
                  isSelected
                    ? "border-[#1D4ED8] bg-[#EFF6FF]"
                    : "border-[#E2E8F0] bg-white hover:border-[#93C5FD]"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-[15px] font-semibold text-[#0F172A]">
                    <Building2 className="h-4 w-4 text-[#1D4ED8]" />
                    {b.building_name}
                  </span>
                  <span className="rounded bg-[#F1F5F9] px-2 py-0.5 text-[11px] font-medium text-[#334155]">
                    {b.flats} Flats
                  </span>
                </div>
                <div className="mt-3 space-y-1 text-[13px] text-[#334155]">
                  <div className="flex justify-between">
                    <span>Daily Energy:</span>
                    <strong className="font-mono">{b.daily_kwh.toLocaleString()} kWh</strong>
                  </div>
                  <div className="flex justify-between">
                    <span>Peak Demand:</span>
                    <strong className="font-mono">
                      {b.peak_kw.toFixed(1)} / {b.configured_capacity_kw} kW
                    </strong>
                  </div>
                  <div className="flex justify-between">
                    <span>Common-Area Meter:</span>
                    <span className="font-mono text-[12px] text-[#64748B]">
                      {b.common_area_meter_id}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span>Opted-In Flats:</span>
                    <span className="text-[#059669] font-medium">
                      {b.participating_flats} / {b.flats}
                    </span>
                  </div>
                </div>
              </button>
            );
          })}
        </div>

        {activeBld && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#BFDBFE] bg-[#F8FAFC] p-3 text-[13px]">
            <span>
              <strong>{activeBld.building_name}</strong>: {activeBld.floors} floors ·{" "}
              {activeBld.flats} flats · Common-area daily usage{" "}
              <strong>{activeBld.common_area_kwh.toFixed(1)} kWh</strong>
            </span>
            <button
              type="button"
              onClick={() => onNavigate("flats")}
              className="rounded-md bg-[#1D4ED8] px-3 py-1.5 text-[12px] font-semibold text-white hover:bg-[#1E40AF]"
            >
              Inspect Building Flats
            </button>
          </div>
        )}
      </Card>

      {/* Society 24h Demand Chart */}
      <Card>
        <div className="flex items-center justify-between">
          <SectionHeader
            title={`Society 24-Hour Load Profile (${data.active_date})`}
            subtitle="Hourly aggregate of all 200 residential flats plus building common-area meters (zero double counting)."
          />
          <Gauge className="h-5 w-5 text-[#1D4ED8]" />
        </div>
        <div className="mt-4 h-72 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.hourly_profile}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
              <XAxis dataKey="hour" tick={{ fontSize: 11, fill: "#64748B" }} />
              <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
              <Tooltip />
              <Area
                type="monotone"
                dataKey="flats_kw"
                stackId="1"
                name="200 Flats (kW)"
                stroke="#1D4ED8"
                fill="#DBEAFE"
              />
              <Area
                type="monotone"
                dataKey="common_area_kw"
                stackId="1"
                name="Common Area (kW)"
                stroke="#64748B"
                fill="#E2E8F0"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </Card>
    </div>
  );
}
