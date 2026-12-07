import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Building2, Clock, Search, Zap } from "lucide-react";
import {
  finalApi,
  type BuildingGridResponse,
  type FinalFlatProfileResponse,
  type GridFlatCell,
} from "../../api/finalClient";
import { FlatProfilePanel } from "../../components/final/FlatProfilePanel";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";
import { Card, INPUT_CLS, KpiCard, PageHeader, SecondaryButton } from "../../components/ui/DesignSystem";

const STATUS_STYLE: Record<GridFlatCell["status_color"], string> = {
  low: "border-[#86EFAC] bg-[#ECFDF5] text-[#065F46] hover:border-[#059669]",
  normal: "border-[#93C5FD] bg-[#EFF6FF] text-[#1E40AF] hover:border-[#1D4ED8]",
  high: "border-[#FCD34D] bg-[#FFFBEB] text-[#92400E] hover:border-[#D97706]",
  very_high: "border-[#FCA5A5] bg-[#FEF2F2] text-[#991B1B] hover:border-[#DC2626]",
  unavailable: "border-[#CBD5E1] bg-[#F1F5F9] text-[#64748B] hover:border-[#94A3B8]",
};

export function BuildingOverviewPage() {
  const [selectedDate, setSelectedDate] = useState("2026-05-15");
  const [hour, setHour] = useState(19);
  const [mode, setMode] = useState("actual");
  const [floor, setFloor] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [highOnly, setHighOnly] = useState(false);
  const [search, setSearch] = useState("");

  const [grid, setGrid] = useState<BuildingGridResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [hovered, setHovered] = useState<GridFlatCell | null>(null);

  const [selectedProfile, setSelectedProfile] = useState<FinalFlatProfileResponse | null>(null);
  const [selectedFlatId, setSelectedFlatId] = useState<string | null>(null);
  const [profileLoading, setProfileLoading] = useState(false);

  const loadGrid = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await finalApi.getBuildingGrid({
        selected_date: selectedDate,
        hour,
        mode,
        floor,
        status_filter: statusFilter,
        high_demand_only: highOnly,
        search,
      });
      setGrid(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load building grid.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadGrid();
  }, [selectedDate, hour, mode, floor, statusFilter, highOnly, search]);

  const openFlatDrawer = async (cell: GridFlatCell) => {
    setSelectedFlatId(cell.flat_id);
    setProfileLoading(true);
    window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
    try {
      const prof = await finalApi.getFlatProfile(cell.flat_id, selectedDate, hour);
      setSelectedProfile(prof);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load flat profile.");
    } finally {
      setProfileLoading(false);
    }
  };

  // Organize 20 floors descending (Floor 20 top .. Floor 1 bottom)
  const floorsRows = useMemo(() => {
    if (!grid) return [];
    const byFloor = new Map<number, GridFlatCell[]>();
    for (const cell of grid.cells) {
      const arr = byFloor.get(cell.floor_number) ?? [];
      arr.push(cell);
      byFloor.set(cell.floor_number, arr);
    }
    return Array.from(byFloor.entries())
      .sort((a, b) => b[0] - a[0])
      .map(([fl, cells]) => ({
        floor: fl,
        cells: [...cells].sort((x, y) => Number(x.flat_number) - Number(y.flat_number)),
      }));
  }, [grid]);

  if (loading && !grid) return <LoadingState label="Loading GreenView Residency 200-flat grid..." />;
  if (error && !grid) return <ErrorBanner title="Grid unavailable" message={error} onRetry={() => void loadGrid()} />;
  if (!grid) return null;

  if (selectedProfile || profileLoading) {
    return (
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SecondaryButton
            onClick={() => setSelectedProfile(null)}
            aria-label="Close flat profile"
          >
            <ArrowLeft className="h-[18px] w-[18px]" />
            Back to 200-Flat Building Grid
          </SecondaryButton>
        </div>
        {profileLoading ? (
          <LoadingState label="Loading detailed flat analysis..." />
        ) : (
          selectedProfile && (
            <>
              <PageHeader
                title={`Individual Flat Profile — Flat ${selectedProfile.flat.flat_number}`}
                subtitle="Dataset-backed consumption, forecast comparison, appliance inventory, and optimization schedule."
              />
              <FlatProfilePanel profile={selectedProfile} />
            </>
          )
        )}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title={`${grid.building_name} — Building Overview`}
        subtitle="Interactive 20-floor, 200-flat smart-meter grid. Hover any flat for telemetry or click to inspect its profile."
        actions={
          <span className="inline-flex h-[42px] items-center rounded-[8px] border border-[#BAE6FD] bg-[#E0F2FE] px-3.5 text-[13px] font-semibold text-[#075985]">
            20 Floors × 10 Flats · {selectedDate}
          </span>
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <KpiCard
          label="Building Topology"
          value={`${grid.total_flats} Flats · ${grid.floors} Floors`}
          subtext={`${grid.total_appliances.toLocaleString()} registered appliances`}
          icon={Building2}
        />
        <KpiCard
          label={`Building Demand (${selectedDate} ${String(hour).padStart(2, "0")}:00)`}
          value={grid.building_hour_kw !== null ? `${grid.building_hour_kw.toFixed(1)} kW` : "Future Horizon"}
          subtext={`Daily peak: ${grid.building_day_peak_kw !== null ? `${grid.building_day_peak_kw.toFixed(1)} kW` : "Predicted"}`}
          icon={Zap}
        />
        <KpiCard
          label="Grid Status Summary"
          value={`${(grid.status_counts.high ?? 0) + (grid.status_counts.very_high ?? 0)} High-Load Flats`}
          subtext={`Low: ${grid.status_counts.low ?? 0} · Normal: ${grid.status_counts.normal ?? 0} · Grey: ${grid.status_counts.unavailable ?? 0}`}
          icon={Clock}
          tone={(grid.status_counts.very_high ?? 0) > 0 ? "warning" : "default"}
        />
      </div>

      {/* Controls & Filters */}
      <Card>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-6">
          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">Date</label>
            <input
              type="date"
              value={selectedDate}
              min="2024-01-01"
              max="2026-06-01"
              onChange={(e) => setSelectedDate(e.target.value)}
              className={`mt-1.5 ${INPUT_CLS}`}
            />
          </div>
          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">
              Hour ({String(hour).padStart(2, "0")}:00)
            </label>
            <input
              type="range"
              min={0}
              max={23}
              value={hour}
              onChange={(e) => setHour(Number(e.target.value))}
              className="mt-4 w-full accent-[#0369A1]"
            />
          </div>
          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">Display Mode</label>
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value)}
              className={`mt-1.5 ${INPUT_CLS}`}
            >
              <option value="actual">Actual Demand</option>
              <option value="predicted">Predicted Demand</option>
              <option value="original_scheduled">Original Scheduled</option>
              <option value="optimized_scheduled">Optimized Scheduled</option>
            </select>
          </div>
          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">Search Flat / Resident</label>
            <div className="relative mt-1.5">
              <Search className="pointer-events-none absolute left-3 top-3 h-[18px] w-[18px] text-[#64748B]" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="e.g. 305 or Divya"
                className={`${INPUT_CLS} pl-9`}
              />
            </div>
          </div>
          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">Floor &amp; Status</label>
            <div className="mt-1.5 flex gap-2">
              <select
                value={floor}
                onChange={(e) => setFloor(e.target.value)}
                className={`${INPUT_CLS} w-1/2 px-2`}
              >
                <option value="ALL">All Floors</option>
                {Array.from({ length: 20 }, (_, i) => 20 - i).map((f) => (
                  <option key={f} value={String(f)}>F{f}</option>
                ))}
              </select>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className={`${INPUT_CLS} w-1/2 px-2`}
              >
                <option value="ALL">All Load</option>
                <option value="low">Low</option>
                <option value="normal">Normal</option>
                <option value="high">High</option>
                <option value="very_high">Very High</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-[12px] font-medium text-[#64748B]">Quick Filter</label>
            <label className="mt-1.5 flex h-[42px] cursor-pointer items-center gap-2 rounded-[8px] border border-[#E2E8F0] bg-[#F4F7FB] px-3 text-[13px] font-medium text-[#0F172A]">
              <input type="checkbox" checked={highOnly} onChange={(e) => setHighOnly(e.target.checked)} className="accent-[#0369A1]" />
              High Demand Only
            </label>
          </div>
        </div>

        {/* Color Legend & Fixed-Height Live Hover Inspector Bar */}
        <div className="mt-5 space-y-2 rounded-[8px] border border-[#E2E8F0] bg-[#F4F7FB] px-4 py-3 text-[12px]">
          <div className="flex flex-wrap items-center gap-4">
            <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-[3px] border border-[#86EFAC] bg-[#ECFDF5]" /> Low (&lt;35%)</span>
            <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-[3px] border border-[#93C5FD] bg-[#E0F2FE]" /> Normal (35–70%)</span>
            <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-[3px] border border-[#FCD34D] bg-[#FFFBEB]" /> High (70–95%)</span>
            <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-[3px] border border-[#FCA5A5] bg-[#FEF2F2]" /> Very High (&ge;95%)</span>
            <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-[3px] border border-[#CBD5E1] bg-[#F1F5F9]" /> Unavailable</span>
          </div>
          <div className="h-5 overflow-hidden truncate leading-5">
            {hovered ? (
              <span className="font-medium text-[#0F172A] tabular-nums">
                Flat <strong>{hovered.flat_number}</strong> · {hovered.resident_name} · {hovered.house_area_sqft} sq.ft. ·{" "}
                Actual: {hovered.actual_kw ?? "N/A"} kW · Pred: {hovered.predicted_kw} kW ·{" "}
                Util: {hovered.capacity_utilization_pct ?? "-"}%
              </span>
            ) : (
              <span className="text-[#64748B]">Hover a flat to inspect telemetry; click to open its full profile.</span>
            )}
          </div>
        </div>

        {/* 20 Floors x 10 Flats Interactive Grid */}
        <div className="mt-5 overflow-x-auto">
          <div className="min-w-[700px] space-y-2" role="grid" aria-label="200-Flat Building Grid">
            {floorsRows.map((row) => (
              <div key={row.floor} className="grid grid-cols-11 items-center gap-2">
                <div className="pr-2 text-right text-[12px] font-semibold text-[#64748B] tabular-nums">
                  Floor {row.floor}
                </div>
                {row.cells.map((cell) => {
                  const isSel = selectedFlatId === cell.flat_id || hovered?.flat_id === cell.flat_id;
                  return (
                    <button
                      key={cell.flat_id}
                      type="button"
                      data-testid={`flat-cell-${cell.flat_number}`}
                      onMouseEnter={() => setHovered(cell)}
                      onFocus={() => setHovered(cell)}
                      onClick={() => void openFlatDrawer(cell)}
                      title={`Flat ${cell.flat_number} (${cell.resident_name}, ${cell.house_area_sqft} sq.ft.) — ${cell.display_kw ?? "N/A"} kW`}
                      className={`rounded-[8px] border px-2 py-2 text-center transition-all duration-150 ${
                        STATUS_STYLE[cell.status_color]
                      } ${isSel ? "bg-[#E0F2FE] ring-2 ring-[#075985] ring-offset-1" : ""} ${
                        cell.matches_filter ? "opacity-100" : "opacity-25"
                      }`}
                    >
                      <div className="text-[12px] font-semibold leading-tight tabular-nums">
                        {cell.flat_number}
                      </div>
                      <div className="mt-0.5 text-[11px] leading-tight tabular-nums opacity-90">
                        {cell.display_kw !== null ? `${cell.display_kw.toFixed(1)} kW` : "N/A"}
                      </div>
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      </Card>
    </div>
  );
}
