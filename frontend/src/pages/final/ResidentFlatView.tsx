import { useEffect, useState } from "react";
import { Download, Home, LogOut } from "lucide-react";
import { finalApi, type FinalFlatProfileResponse } from "../../api/finalClient";
import { FlatProfilePanel } from "../../components/final/FlatProfilePanel";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";
import { INPUT_CLS, PageHeader, PrimaryButton, SecondaryButton } from "../../components/ui/DesignSystem";
import { useGlobalDate } from "../../context/GlobalDateContext";

export function ResidentFlatView({
  flatNumber,
  residentName,
  onLogout,
}: {
  flatNumber: string;
  residentName: string;
  onLogout: () => void;
}) {
  const { selectedDate, setSelectedDate, minDate, maxDate } = useGlobalDate();
  const [hour, setHour] = useState(19);
  const [profile, setProfile] = useState<FinalFlatProfileResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadFlat = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await finalApi.getMyResidentProfile(selectedDate, hour);
      setProfile(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load your flat profile.");
    } finally {
      setLoading(false);
    }
  };

  const handleDownloadPdf = async () => {
    setDownloading(true);
    try {
      const blob = await finalApi.downloadResidentReportPdf(selectedDate);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `gridsmart_flat_${flatNumber}_${selectedDate}_report.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to download PDF report.");
    } finally {
      setDownloading(false);
    }
  };

  useEffect(() => {
    void loadFlat();
  }, [flatNumber, selectedDate, hour]);

  return (
    <div className="min-h-screen bg-[#F7F9FC] text-[#0F172A]">
      <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-white">
        <div className="mx-auto flex h-14 max-w-[1280px] items-center justify-between gap-4 px-5">
          <div className="flex items-center gap-2.5">
            <img src="/gridsmart-logo.png" alt="GridSmart" className="h-8 w-8 rounded-full object-contain" />
            <span className="text-[15.5px] font-bold tracking-[-0.015em] text-[#0F172A]">
              GridSmart
            </span>
            <span className="text-[#CBD5E1]" aria-hidden="true">/</span>
            <span className="text-[13px] font-medium text-[#64748B]">Resident Portal</span>
            <span className="text-[#CBD5E1]" aria-hidden="true">/</span>
            <span className="inline-flex items-center gap-1 rounded-md bg-[#0A3D6B] px-2.5 py-0.5 text-[12px] font-medium text-white">
              <Home className="h-3 w-3" aria-hidden="true" />
              Flat {flatNumber}
            </span>
          </div>
          <SecondaryButton onClick={onLogout} className="!h-9 !px-3 !text-[12.5px]">
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            Sign Out
          </SecondaryButton>
        </div>
      </header>

      <main className="animate-page-enter mx-auto max-w-[1280px] space-y-6 px-6 py-6">
        <PageHeader
          title={`Welcome, ${residentName} — Flat ${flatNumber}`}
          subtitle="Your flat electricity consumption, 24-hour demand forecast, appliances, and recommended schedule."
          actions={
            <div className="flex flex-wrap items-center gap-2.5">
              <input
                type="date"
                aria-label="Select Date"
                value={selectedDate}
                min={minDate}
                max={maxDate}
                onChange={(e) => setSelectedDate(e.target.value)}
                className={`${INPUT_CLS} !w-40`}
              />
              <select
                aria-label="Select Hour"
                value={hour}
                onChange={(e) => setHour(Number(e.target.value))}
                className={`${INPUT_CLS} !w-28`}
              >
                {Array.from({ length: 24 }, (_, h) => (
                  <option key={h} value={h}>
                    {String(h).padStart(2, "0")}:00
                  </option>
                ))}
              </select>
              <PrimaryButton
                onClick={() => void handleDownloadPdf()}
                disabled={downloading}
                className="!h-9 !px-3 !text-[12.5px]"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                {downloading ? "Exporting..." : "Download PDF Report"}
              </PrimaryButton>
            </div>
          }
        />

        {error && <ErrorBanner title="Unable to load flat data" message={error} onRetry={() => void loadFlat()} />}
        {loading && !profile ? (
          <LoadingState label={`Loading Flat ${flatNumber} profile...`} />
        ) : (
          profile && <FlatProfilePanel profile={profile} />
        )}
      </main>
    </div>
  );
}
