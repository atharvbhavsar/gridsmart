import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Building2, Calendar, Clock, Search, Zap } from "lucide-react";
import {
  finalApi,
  type BuildingGridResponse,
  type FinalFlatProfileResponse,
  type GridFlatCell,
} from "../../api/finalClient";
import { FlatProfilePanel } from "../../components/final/FlatProfilePanel";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";
import { Card, INPUT_CLS, KpiCard, PageHeader, SecondaryButton } from "../../components/ui/DesignSystem";
import { useGlobalDate } from "../../context/GlobalDateContext";

const STATUS_STYLE: Record<GridFlatCell["status_color"], string> = {
  low: "border-[#86EFAC] bg-[#DCFCE7]/80 text-[#14532D] transition-all duration-150 hover:z-10 hover:-translate-y-0.5 hover:border-[#22C55E] hover:shadow-sm",
  normal: "border-[#A5B4FC] bg-[#E0E7FF]/80 text-[#1E3A8A] transition-all duration-150 hover:z-10 hover:-translate-y-0.5 hover:border-[#6366F1] hover:shadow-sm",
  high: "border-[#FCD34D] bg-[#FEF3C7]/85 text-[#92400E] transition-all duration-150 hover:z-10 hover:-translate-y-0.5 hover:border-[#D97706] hover:shadow-sm",
  very_high: "border-[#FCA5A5] bg-[#FEE2E2]/85 text-[#991B1B] transition-all duration-150 hover:z-10 hover:-translate-y-0.5 hover:border-[#DC2626] hover:shadow-sm",
  unavailable: "border-[#E2E8F0] bg-[#F1F5F9] text-[#64748B] transition-all duration-150 hover:border-[#94A3B8]",
};

export function BuildingOverviewPage() {
  const { selectedDate, setSelectedDate } = useGlobalDate();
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

  useEffect(() => {
    if (!selectedFlatId) return;
    let cancelled = false;
    setProfileLoading(true);
    void finalApi
      .getFlatProfile(selectedFlatId, selectedDate, hour)
      .then((prof) => {
        if (!cancelled) setSelectedProfile(prof);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load flat profile.");
        }
      })
      .finally(() => {
        if (!cancelled) setProfileLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedFlatId, selectedDate, hour]);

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
          <span className="inline-flex h-10 items-center gap-2 rounded-lg bg-[#0A3D6B] px-3.5 text-[12.5px] font-medium text-white shadow-[0_1px_2px_rgba(10,61,107,0.18)]">
            <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
            <span>20 Floors × 10 Flats · {selectedDate}</span>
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
              max="2028-12-31"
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
              className="mt-4 w-full accent-[#0A3D6B]"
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
            <label className="mt-1.5 flex h-[40px] cursor-pointer items-center gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 text-[13px] font-medium text-[#0F172A]">
              <input type="checkbox" checked={highOnly} onChange={(e) => setHighOnly(e.target.checked)} className="accent-[#0A3D6B]" />
              High Demand Only
            </label>
          </div>
        </div>

        {/* Circular-Dot Color Legend & Live Telemetry Inspector */}
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 text-[12px]">
          <div className="flex flex-wrap items-center gap-4">
            <span className="inline-flex items-center gap-1.5 font-medium text-[#334155]">
              <span className="h-2.5 w-2.5 rounded-full border border-[#22C55E] bg-[#86EFAC]" /> Low (&lt;35%)
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium text-[#334155]">
              <span className="h-2.5 w-2.5 rounded-full border border-[#6366F1] bg-[#A5B4FC]" /> Normal (35–70%)
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium text-[#334155]">
              <span className="h-2.5 w-2.5 rounded-full border border-[#D97706] bg-[#FCD34D]" /> High (70–95%)
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium text-[#334155]">
              <span className="h-2.5 w-2.5 rounded-full border border-[#DC2626] bg-[#FCA5A5]" /> Very High (&ge;95%)
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium text-[#64748B]">
              <span className="h-2.5 w-2.5 rounded-full border border-[#94A3B8] bg-[#CBD5E1]" /> Unavailable
            </span>
          </div>
          <div className="truncate font-mono-num text-[12px]">
            {hovered ? (
              <span className="font-medium text-[#0F172A] tabular-nums">
                Flat <strong>{hovered.flat_number}</strong> · {hovered.resident_name} · Actual: {hovered.actual_kw ?? "N/A"} kW · Pred: {hovered.predicted_kw} kW
              </span>
            ) : (
              <span className="text-[#64748B]">Select a flat tile to inspect unit telemetry</span>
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
                      className={`rounded-lg border px-2 py-2 text-center ${
                        STATUS_STYLE[cell.status_color]
                      } ${isSel ? "ring-2 ring-[#0A3D6B] ring-offset-1" : ""} ${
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
