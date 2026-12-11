import { useEffect, useState } from "react";
import { ArrowLeft, Building2, Search } from "lucide-react";
import {
  finalApi,
  type FinalFlatProfileResponse,
  type GridFlatCell,
} from "../../api/finalClient";
import { FlatProfilePanel } from "../../components/final/FlatProfilePanel";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";
import { Card, INPUT_CLS, PageHeader, SecondaryButton } from "../../components/ui/DesignSystem";
import { useGlobalDate } from "../../context/GlobalDateContext";

export function FinalFlatManagementPage() {
  const { selectedDate, setSelectedDate, minDate, maxDate } = useGlobalDate();
  const [flats, setFlats] = useState<GridFlatCell[]>([]);
  const [search, setSearch] = useState("");
  const [floor, setFloor] = useState("ALL");
  const [scheduleChangeOnly, setScheduleChangeOnly] = useState(false);
  const [pageIdx, setPageIdx] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [profile, setProfile] = useState<FinalFlatProfileResponse | null>(null);
  const [profLoading, setProfLoading] = useState(false);

  const PAGE_SIZE = 10;

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await finalApi.getBuildingGrid({
        selected_date: selectedDate,
        hour: 19,
        mode: "actual",
        floor,
        schedule_change_only: scheduleChangeOnly,
        search,
      });
      setFlats(res.cells.filter((c) => c.matches_filter));
      setPageIdx(0);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load flat list.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [selectedDate, search, floor, scheduleChangeOnly]);

  useEffect(() => {
    if (!profile) return;
    const fid = profile.flat.flat_id;
    let cancelled = false;
    setProfLoading(true);
    void finalApi
      .getFlatProfile(fid, selectedDate, 19)
      .then((next) => {
        if (!cancelled) setProfile(next);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load flat profile.");
        }
      })
      .finally(() => {
        if (!cancelled) setProfLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedDate]);

  const openFlat = async (fid: string) => {
    setProfLoading(true);
    try {
      setProfile(await finalApi.getFlatProfile(fid, selectedDate, 19));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load flat profile.");
    } finally {
      setProfLoading(false);
    }
  };

  if (profile) {
    return (
      <div className="space-y-6">
        <SecondaryButton onClick={() => setProfile(null)}>
          <ArrowLeft className="h-[18px] w-[18px]" />
          Back to All 200 Flats
        </SecondaryButton>
        <FlatProfilePanel profile={profile} />
      </div>
    );
  }

  const totalPages = Math.max(1, Math.ceil(flats.length / PAGE_SIZE));
  const pagedFlats = flats.slice(pageIdx * PAGE_SIZE, (pageIdx + 1) * PAGE_SIZE);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Flat Management"
        subtitle="Directory of all 200 flats in GreenView Residency with house area, meter telemetry, and schedule change status."
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <label htmlFor="flat-mgmt-date" className="text-[12px] font-medium text-[#64748B]">
                Date
              </label>
              <input
                id="flat-mgmt-date"
                type="date"
                value={selectedDate}
                min={minDate}
                max={maxDate}
                onChange={(e) => setSelectedDate(e.target.value)}
                className={`${INPUT_CLS} !w-40`}
              />
            </div>
            <span className="inline-flex h-10 items-center gap-2 rounded-lg border border-[#E2E8F0] bg-white px-3.5 text-[12.5px] font-semibold text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
              <Building2 className="h-4 w-4 text-[#0A3D6B]" aria-hidden="true" />
              <span>200 Flats · 20 Floors</span>
            </span>
          </div>
        }
      />

      {error && <ErrorBanner title="Error" message={error} onRetry={() => void load()} />}

      <Card>
        <div className="flex flex-wrap items-center gap-4">
          <div className="relative min-w-[240px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-3 h-[18px] w-[18px] text-[#64748B]" />
            <input
              type="text"
              placeholder="Search flat number (e.g. 305) or resident name..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className={`${INPUT_CLS} pl-9`}
            />
          </div>
          <select
            value={floor}
            onChange={(e) => setFloor(e.target.value)}
            className="h-[40px] rounded-lg border border-[#E2E8F0] bg-white px-3 text-[13px] text-[#0F172A] focus:border-[#0A3D6B] focus:outline-none"
          >
            <option value="ALL">All 20 Floors</option>
            {Array.from({ length: 20 }, (_, i) => 20 - i).map((fl) => (
              <option key={fl} value={String(fl)}>
                Floor {fl}
              </option>
            ))}
          </select>
          <label className="inline-flex h-[40px] cursor-pointer items-center gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 text-[13px] font-medium text-[#0F172A]">
            <input
              type="checkbox"
              checked={scheduleChangeOnly}
              onChange={(e) => setScheduleChangeOnly(e.target.checked)}
              className="accent-[#0A3D6B]"
            />
            Schedule Change Required
          </label>
          <span className="ml-auto text-[13px] text-[#64748B] tabular-nums">
            Showing {flats.length} flats
          </span>
        </div>

        {(loading || profLoading) && (
          <div className="mt-4">
            <LoadingState label="Loading flat records..." />
          </div>
        )}

        <div className="mt-4 overflow-x-auto rounded-[8px] border border-[#E2E8F0]">
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[12px] font-semibold text-[#64748B]">
              <tr>
                <th className="px-4 py-3">Flat</th>
                <th className="px-4 py-3">Floor</th>
                <th className="px-4 py-3">Resident</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3 text-right">Area (sq.ft.)</th>
                <th className="px-4 py-3 text-right">Occupants</th>
                <th className="px-4 py-3 text-right">19:00 Load (kW)</th>
                <th className="px-4 py-3">Schedule Status</th>
                <th className="px-4 py-3">Meter</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0] bg-white">
              {pagedFlats.map((f) => (
                <tr key={f.flat_id} className="transition-colors duration-150 hover:bg-[#F8FAFC]">
                  <td className="px-4 py-3 font-semibold text-[#0F172A] tabular-nums">{f.flat_number}</td>
                  <td className="px-4 py-3 text-[#475569] tabular-nums">{f.floor_number}</td>
                  <td className="px-4 py-3 text-[#0F172A]">{f.resident_name}</td>
                  <td className="px-4 py-3 text-[#475569]">{f.flat_type}</td>
                  <td className="px-4 py-3 text-right font-mono-num text-[#0F172A]">
                    {f.house_area_sqft.toLocaleString()}
                  </td>
                  <td className="px-4 py-3 text-right font-mono-num text-[#475569]">{f.occupants}</td>
                  <td
                    className={`px-4 py-3 text-right font-mono-num ${
                      f.actual_kw !== null && f.actual_kw >= 4.5
                        ? "font-semibold text-[#0A3D6B]"
                        : "font-medium text-[#0F172A]"
                    }`}
                  >
                    {f.actual_kw !== null ? f.actual_kw.toFixed(2) : "—"}
                  </td>
                  <td className="px-4 py-3">
                    {f.schedule_change_required ? (
                      <span className="inline-flex items-center rounded-full border border-[#E7D8C3] bg-[#F5EFE6] px-2.5 py-0.5 text-[11.5px] font-medium text-[#7C5A32]">
                        Schedule Change Required
                      </span>
                    ) : (
                      <span className="inline-flex items-center rounded-full border border-[#E2E8F0] bg-[#F1F5F9] px-2.5 py-0.5 text-[11.5px] font-medium text-[#475569]">
                        No Change
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-[12px] font-medium text-[#15803D]">
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          f.meter_status.toLowerCase() === "active"
                            ? "bg-[#16A34A]"
                            : "bg-[#94A3B8]"
                        }`}
                      />
                      <span className="capitalize">{f.meter_status}</span>
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <SecondaryButton
                      onClick={() => void openFlat(f.flat_id)}
                      className="!h-8 !px-3 !text-[12px]"
                    >
                      View Profile
                    </SecondaryButton>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Clean Pagination */}
        {totalPages > 1 && (
          <div className="mt-4 flex items-center justify-between text-[13px] text-[#64748B]">
            <span className="tabular-nums">
              Page {pageIdx + 1} of {totalPages} · {PAGE_SIZE} units per floor
            </span>
            <div className="flex items-center gap-2">
              <SecondaryButton
                disabled={pageIdx === 0}
                onClick={() => setPageIdx((p) => Math.max(0, p - 1))}
              >
                Previous
              </SecondaryButton>
              <SecondaryButton
                disabled={pageIdx + 1 >= totalPages}
                onClick={() => setPageIdx((p) => Math.min(totalPages - 1, p + 1))}
              >
                Next
              </SecondaryButton>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
