import { useEffect, useRef, useState, type FormEvent } from "react";
import { CheckCircle2, Download, Edit3, Gauge, Home, LogOut, Radio, Save, X } from "lucide-react";
import {
  finalApi,
  type FinalFlatProfileResponse,
  type ResidentLivePayload,
} from "../../api/finalClient";
import { FlatProfilePanel } from "../../components/final/FlatProfilePanel";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";
import {
  Card,
  INPUT_CLS,
  PageHeader,
  PrimaryButton,
  SecondaryButton,
} from "../../components/ui/DesignSystem";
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
  const [liveData, setLiveData] = useState<ResidentLivePayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editingProfile, setEditingProfile] = useState(false);
  const [savingProfile, setSavingProfile] = useState(false);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);

  const [editName, setEditName] = useState(residentName);
  const [editPhone, setEditPhone] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [editOcc, setEditOcc] = useState(2);

  const lastRecSigRef = useRef<string>("");

  const loadFlat = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await finalApi.getMyResidentProfile(selectedDate, hour);
      setProfile(res);
      setEditName(res.flat.resident_name);
      setEditPhone(res.flat.resident_phone_number);
      setEditEmail(res.flat.resident_email_id);
      setEditOcc(res.flat.occupants);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load your flat profile.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadFlat();
    void finalApi.setLiveContext(selectedDate, hour).catch(() => {});
  }, [flatNumber, selectedDate, hour]);

  useEffect(() => {
    let token = "";
    try {
      token = window.sessionStorage.getItem("gridsmart_token") ?? "";
    } catch {
      /* ignore */
    }
    if (!token) return;
    let active = true;
    const ws = new WebSocket(finalApi.residentLiveWsUrl(token));
    ws.onmessage = (ev) => {
      if (!active) return;
      try {
        const next = JSON.parse(ev.data) as ResidentLivePayload;
        setLiveData(next);
        const sig = JSON.stringify(
          (next.recommendations ?? []).map((r) => `${r.request_id}:${r.recommended_time}`)
        );
        if (lastRecSigRef.current && sig !== lastRecSigRef.current) {
          void loadFlat();
        }
        lastRecSigRef.current = sig;
      } catch {
        /* ignore */
      }
    };
    return () => {
      active = false;
      ws.close();
    };
  }, [flatNumber]);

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

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    setError(null);
    setSaveNotice(null);
    try {
      await finalApi.updateMyResidentProfile({
        resident_name: editName,
        resident_phone_number: editPhone,
        resident_email_id: editEmail,
        occupants: editOcc,
      });
      setEditingProfile(false);
      setSaveNotice("Your resident profile has been updated.");
      await loadFlat();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update profile.");
    } finally {
      setSavingProfile(false);
    }
  };

  const handleSaveAppliances = async (
    appliances: Array<{
      device_id: string;
      quantity: number;
      rated_power_kw: number;
      typical_operating_hours: number;
      is_flexible: boolean;
    }>
  ) => {
    setError(null);
    setSaveNotice(null);
    await finalApi.updateMyResidentAppliances(appliances);
    setSaveNotice("Your registered appliance inventory has been updated.");
    await loadFlat();
  };

  const liveKw = liveData?.flat_reading?.power_kw ?? profile?.consumption_summary.selected_hour_kw ?? 0;
  const maxAllowedKw = profile?.flat.maximum_allowed_load_kw ?? 10;
  const displayName = profile?.flat.resident_name ?? residentName;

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
          <div className="flex items-center gap-2">
            <SecondaryButton
              onClick={() => {
                setEditingProfile((prev) => !prev);
                setSaveNotice(null);
              }}
              className="!h-9 !px-3 !text-[12.5px]"
            >
              <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
              {editingProfile ? "Close Editor" : "Edit Profile"}
            </SecondaryButton>
            <SecondaryButton onClick={onLogout} className="!h-9 !px-3 !text-[12.5px]">
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              Sign Out
            </SecondaryButton>
          </div>
        </div>
      </header>

      <main className="animate-page-enter mx-auto max-w-[1280px] space-y-6 px-6 py-6">
        <PageHeader
          title={`Welcome, ${displayName} — Flat ${flatNumber}`}
          subtitle={`Selected Date: ${selectedDate} · Live virtual smart meter, 24h demand forecast, appliances, and schedule updates.`}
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

        {saveNotice && (
          <div className="flex items-center gap-2 rounded-lg border border-[#A7F3D0] bg-[#ECFDF5] px-4 py-2.5 text-[13px] font-medium text-[#059669]">
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
            <span>{saveNotice}</span>
          </div>
        )}

        {editingProfile && (
          <Card>
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-[15px] font-semibold text-[#0F172A]">Edit Resident Profile</h2>
                <p className="text-[12.5px] text-[#64748B]">
                  Update your contact details and household occupant count for Flat {flatNumber}.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditingProfile(false)}
                className="rounded p-1 text-[#64748B] hover:bg-[#F1F5F9]"
                aria-label="Close profile editor"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleSaveProfile} className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Resident Name</label>
                <input
                  type="text"
                  required
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  className={`mt-1 ${INPUT_CLS}`}
                />
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Phone Number</label>
                <input
                  type="text"
                  required
                  value={editPhone}
                  onChange={(e) => setEditPhone(e.target.value)}
                  className={`mt-1 ${INPUT_CLS}`}
                />
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Email Address</label>
                <input
                  type="email"
                  required
                  value={editEmail}
                  onChange={(e) => setEditEmail(e.target.value)}
                  className={`mt-1 ${INPUT_CLS}`}
                />
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Occupants</label>
                <input
                  type="number"
                  min={1}
                  max={20}
                  required
                  value={editOcc}
                  onChange={(e) => setEditOcc(Number(e.target.value))}
                  className={`mt-1 ${INPUT_CLS}`}
                />
              </div>
              <div className="flex items-center gap-2 sm:col-span-2 lg:col-span-4">
                <PrimaryButton type="submit" disabled={savingProfile} className="!h-9 !px-4 !text-[12.5px]">
                  <Save className="h-3.5 w-3.5" aria-hidden="true" />
                  {savingProfile ? "Saving..." : "Save Changes"}
                </PrimaryButton>
                <SecondaryButton
                  type="button"
                  onClick={() => setEditingProfile(false)}
                  className="!h-9 !px-4 !text-[12.5px]"
                >
                  Cancel
                </SecondaryButton>
              </div>
            </form>
          </Card>
        )}

        {/* Realistic Big Digital Smart Meter */}
        <Card className="!border-[#CBD5E1] !bg-white !p-5">
          <div className="grid grid-cols-1 items-center gap-5 lg:grid-cols-12">
            {/* Digital LCD Readout */}
            <div className="rounded-xl border border-[#1E293B] bg-[#0F172A] p-5 text-white shadow-inner lg:col-span-5">
              <div className="flex items-center justify-between text-[11px] font-medium uppercase tracking-wider text-[#94A3B8]">
                <span className="inline-flex items-center gap-1.5">
                  <Radio className="h-3.5 w-3.5 animate-pulse text-[#34D399]" aria-hidden="true" />
                  LIVE · {liveData?.monitoring_time ?? `${String(hour).padStart(2, "0")}:00`}
                </span>
                <span className="font-mono text-[#38BDF8]">
                  {liveData?.flat_reading?.meter_id ?? profile?.flat.meter_id ?? `MTR_${flatNumber}`}
                </span>
              </div>
              <div className="mt-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[44px] font-bold leading-none tracking-tight tabular-nums text-[#34D399]">
                  {liveKw.toFixed(2)}
                </span>
                <span className="text-[18px] font-semibold text-[#94A3B8]">kW</span>
              </div>
              <div className="mt-3 flex items-center justify-between border-t border-[#1E293B] pt-2.5 text-[11.5px] text-[#CBD5E1]">
                <span>
                  {(liveData?.flat_reading?.voltage_v ?? 230.0).toFixed(1)} V ·{" "}
                  {(liveData?.flat_reading?.current_a ?? 0).toFixed(2)} A ·{" "}
                  {(liveData?.flat_reading?.frequency_hz ?? 50.0).toFixed(2)} Hz · PF{" "}
                  {(liveData?.flat_reading?.power_factor ?? 0.95).toFixed(2)}
                </span>
                <span className="rounded bg-[#1E293B] px-2 py-0.5 text-[10.5px] text-[#38BDF8]">
                  Simulated Smart Meter
                </span>
              </div>
            </div>

            {/* Meter Telemetry */}
            <div className="space-y-4 lg:col-span-7">
              <div className="flex items-center gap-2">
                <Gauge className="h-5 w-5 text-[#0A3D6B]" aria-hidden="true" />
                <div>
                  <h2 className="text-[15px] font-semibold text-[#0F172A]">
                    Real-Time Flat Smart Meter Telemetry
                  </h2>
                  <p className="text-[12px] text-[#64748B]">
                    {liveData?.optimization_status ?? "Streaming every 2 seconds via WebSocket"}
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 text-[12.5px] sm:grid-cols-2">
                <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3.5">
                  <div className="text-[11px] text-[#64748B]">Cumulative Meter Reading</div>
                  <div className="mt-0.5 font-mono text-[18px] font-bold text-[#0F172A]">
                    {(liveData?.flat_reading?.cumulative_kwh ?? 0).toFixed(3)} kWh
                  </div>
                </div>
                <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3.5">
                  <div className="text-[11px] text-[#64748B]">Sanctioned / Max Allowed Load</div>
                  <div className="mt-0.5 font-mono text-[18px] font-bold text-[#0F172A]">
                    {profile?.flat.sanctioned_load_kw ?? "-"} / {maxAllowedKw} kW
                  </div>
                </div>
              </div>
            </div>
          </div>
        </Card>

        {error && <ErrorBanner title="Unable to load flat data" message={error} onRetry={() => void loadFlat()} />}
        {loading && !profile ? (
          <LoadingState label={`Loading Flat ${flatNumber} profile...`} />
        ) : (
          profile && (
            <FlatProfilePanel profile={profile} onSaveAppliances={handleSaveAppliances} />
          )
        )}
      </main>
    </div>
  );
}
