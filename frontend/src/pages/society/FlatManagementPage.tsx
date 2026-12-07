import { useEffect, useState } from "react";
import { ArrowLeft, Cpu, Home, Mail, Phone, Search, ShieldCheck, User } from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  societyApi,
  type FlatListItem,
  type FlatProfileResponse,
} from "../../api/societyClient";
import { Card, KpiCard, PageHeader, SectionHeader } from "../../components/ui/DesignSystem";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";

export function FlatManagementPage() {
  const [flats, setFlats] = useState<FlatListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [refDate, setRefDate] = useState("");
  const [building, setBuilding] = useState("ALL");
  const [floor, setFloor] = useState("ALL");
  const [flatType, setFlatType] = useState("ALL");
  const [participation, setParticipation] = useState("ALL");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedProfile, setSelectedProfile] = useState<FlatProfileResponse | null>(null);
  const [profileLoading, setProfileLoading] = useState(false);

  const loadFlats = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await societyApi.listFlats({
        building,
        floor,
        flat_type: flatType,
        participation,
        search,
      });
      setFlats(res.flats);
      setTotal(res.total);
      setRefDate(res.reference_date);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load flats.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadFlats();
  }, [building, floor, flatType, participation, search]);

  const openProfile = async (flatId: string) => {
    setProfileLoading(true);
    try {
      const p = await societyApi.getFlatProfile(flatId);
      setSelectedProfile(p);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load flat profile.");
    } finally {
      setProfileLoading(false);
    }
  };

  if (selectedProfile) {
    const p = selectedProfile;
    const chartData = [
      ...p.historical_series.slice(-24).map((h) => ({
        hour: h.hour.slice(-5),
        historical_kw: h.power_kw,
        predicted_kw: null as number | null,
      })),
      ...p.predicted_series.map((pr) => ({
        hour: pr.hour,
        historical_kw: null as number | null,
        predicted_kw: pr.predicted_kw,
      })),
    ];

    return (
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => setSelectedProfile(null)}
            className="inline-flex items-center gap-2 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to All 200 Flats
          </button>
          <span className="rounded-md border border-[#BFDBFE] bg-[#EFF6FF] px-2.5 py-1 text-[12px] font-medium text-[#1D4ED8]">
            {p.contact_disclaimer}
          </span>
        </div>

        <PageHeader
          title={`Flat ${p.flat.flat_number} — ${p.flat.building_name} (Floor ${p.flat.floor_number})`}
          subtitle={`${p.flat.flat_type} · ${p.flat.floor_area_sqft} sq.ft · ${p.flat.occupants} occupants · Sanctioned Load ${p.flat.sanctioned_load_kw} kW`}
        />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <KpiCard
            label="Daily Consumption"
            value={`${p.consumption.daily_kwh} kWh`}
            subtext={`Est. daily charge: INR ${p.consumption.estimated_daily_charge_inr}`}
            icon={Home}
          />
          <KpiCard
            label="Weekly / Monthly"
            value={`${p.consumption.weekly_kwh} kWh`}
            subtext={`30-day total: ${p.consumption.monthly_kwh} kWh`}
            icon={Cpu}
          />
          <KpiCard
            label="Smart Meter"
            value={p.meter.meter_id}
            subtext={`Status: ${p.meter.meter_status} (${p.meter.interval_minutes}-min)`}
            icon={ShieldCheck}
          />
          <KpiCard
            label="Optimization Consent"
            value={p.resident.optimization_consent ? "Opted In" : "Opted Out"}
            subtext={
              p.estimated_cost_savings_inr > 0
                ? `Est. savings: INR ${p.estimated_cost_savings_inr}`
                : "Run society optimization to compute savings"
            }
            icon={User}
            tone={p.resident.optimization_consent ? "success" : "default"}
          />
        </div>

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <Card>
            <SectionHeader
              title="Fictional Resident Profile"
              subtitle="Simulated identity & non-contactable placeholders"
            />
            <div className="mt-4 space-y-2.5 text-[13px] text-[#334155]">
              <div className="flex items-center gap-2">
                <User className="h-4 w-4 text-[#1D4ED8]" />
                <strong>{p.resident.resident_name}</strong> ({p.resident.resident_id})
              </div>
              <div className="flex items-center gap-2">
                <Phone className="h-4 w-4 text-[#64748B]" />
                <span className="font-mono">{p.resident.phone_number}</span>
                <span className="rounded bg-[#F1F5F9] px-1.5 py-0.5 text-[10px] text-[#64748B]">
                  Non-dialable Demo
                </span>
              </div>
              <div className="flex items-center gap-2">
                <Mail className="h-4 w-4 text-[#64748B]" />
                <span className="font-mono text-[12px]">{p.resident.email_id}</span>
              </div>
              <div className="pt-2 text-[12px] text-[#64748B]">
                Family Members: {p.resident.family_members} · Notification:{" "}
                {p.resident.notification_preference}
              </div>
            </div>
          </Card>

          <Card className="lg:col-span-2">
            <SectionHeader
              title="Flat Historical & Predicted 24-Hour Demand"
              subtitle="Last 24h observed smart-meter load and next 24h shared XGBoost forecast (kW)."
            />
            <div className="mt-4 h-60 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="hour" tick={{ fontSize: 11, fill: "#64748B" }} />
                  <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
                  <Tooltip />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="historical_kw"
                    name="Historical (kW)"
                    stroke="#0F172A"
                    dot={false}
                    strokeWidth={2}
                  />
                  <Line
                    type="monotone"
                    dataKey="predicted_kw"
                    name="Predicted 24h (kW)"
                    stroke="#1D4ED8"
                    dot={false}
                    strokeWidth={2}
                    strokeDasharray="4 4"
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>
        </div>

        {/* Registered Appliances */}
        <Card>
          <SectionHeader
            title={`Registered Appliances (${p.appliances.length})`}
            subtitle="Flexible appliances can be shifted when resident consent is enabled; essential loads remain fixed."
          />
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[12px] text-[#64748B]">
                <tr>
                  <th className="px-3 py-2">Device</th>
                  <th className="px-3 py-2">Category</th>
                  <th className="px-3 py-2">Qty</th>
                  <th className="px-3 py-2">Rated kW</th>
                  <th className="px-3 py-2">Duration</th>
                  <th className="px-3 py-2">Allowed Window</th>
                  <th className="px-3 py-2">Flexibility</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {p.appliances.map((a) => (
                  <tr key={a.device_id}>
                    <td className="px-3 py-2 font-medium text-[#0F172A]">{a.device_name}</td>
                    <td className="px-3 py-2 text-[#64748B]">{a.category}</td>
                    <td className="px-3 py-2">{a.quantity}</td>
                    <td className="px-3 py-2 font-mono">{a.rated_power_kw.toFixed(2)} kW</td>
                    <td className="px-3 py-2">{a.duration_hours} h</td>
                    <td className="px-3 py-2 font-mono text-[12px]">{a.allowed_window}</td>
                    <td className="px-3 py-2">
                      {a.is_flexible ? (
                        <span className="rounded bg-[#ECFDF5] px-2 py-0.5 text-[11px] font-medium text-[#059669]">
                          Flexible {a.is_interruptible ? "(Interruptible)" : "(Contiguous)"}
                        </span>
                      ) : (
                        <span className="rounded bg-[#F1F5F9] px-2 py-0.5 text-[11px] text-[#64748B]">
                          Non-Flexible Essential
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        {p.optimization_recommendations.length > 0 && (
          <Card>
            <SectionHeader
              title="Flat Optimization Recommendations"
              subtitle="Generated by the latest coordinated society MILP run."
            />
            <div className="mt-3 space-y-2">
              {p.optimization_recommendations.map((rec) => (
                <div
                  key={rec.request_id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#E2E8F0] bg-[#ECFDF5] px-4 py-2.5 text-[13px]"
                >
                  <div>
                    <strong>{rec.device_name}</strong>: {rec.original_intervals} →{" "}
                    <strong className="text-[#059669]">{rec.recommended_intervals}</strong> (
                    {rec.delivered_energy_kwh} kWh preserved)
                  </div>
                  <div className="font-mono font-semibold text-[#059669]">
                    Savings: INR {rec.estimated_cost_savings_inr.toFixed(2)}
                  </div>
                </div>
              ))}
            </div>
          </Card>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Flat Management — GreenView Residency (200 Flats)"
        subtitle="Search by flat number or fictional resident name, filter by building/floor/type, and inspect individual smart-meter profiles."
      />

      {error && <ErrorBanner title="Error" message={error} onRetry={() => void loadFlats()} />}

      <Card>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[#64748B]" />
            <input
              type="text"
              placeholder="Search flat (A-101) or resident..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full rounded-md border border-[#E2E8F0] bg-white py-1.5 pl-8 pr-3 text-[13px] text-[#0F172A]"
            />
          </div>
          <select
            value={building}
            onChange={(e) => setBuilding(e.target.value)}
            className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[13px]"
          >
            <option value="ALL">All Buildings (A–D)</option>
            <option value="BLD_A">Building A</option>
            <option value="BLD_B">Building B</option>
            <option value="BLD_C">Building C</option>
            <option value="BLD_D">Building D</option>
          </select>
          <select
            value={floor}
            onChange={(e) => setFloor(e.target.value)}
            className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[13px]"
          >
            <option value="ALL">All Floors (1–10)</option>
            {Array.from({ length: 10 }, (_, i) => i + 1).map((fl) => (
              <option key={fl} value={String(fl)}>
                Floor {fl}
              </option>
            ))}
          </select>
          <select
            value={flatType}
            onChange={(e) => setFlatType(e.target.value)}
            className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[13px]"
          >
            <option value="ALL">All Flat Types</option>
            <option value="1 BHK">1 BHK</option>
            <option value="2 BHK">2 BHK</option>
            <option value="3 BHK">3 BHK</option>
          </select>
          <select
            value={participation}
            onChange={(e) => setParticipation(e.target.value)}
            className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[13px]"
          >
            <option value="ALL">All Participation</option>
            <option value="yes">Opted In Only</option>
            <option value="no">Opted Out Only</option>
          </select>
        </div>

        <div className="mt-3 text-[12px] text-[#64748B]">
          Showing <strong>{total}</strong> flats (Daily consumption for {refDate || "latest day"}).
          Fictional contact numbers &amp; emails are isolated inside each individual flat profile.
        </div>

        {(loading || profileLoading) && <LoadingState label="Loading flats..." />}

        <div className="mt-4 max-h-[540px] overflow-auto rounded-lg border border-[#E2E8F0]">
          <table className="w-full text-left text-[13px]">
            <thead className="sticky top-0 border-b border-[#E2E8F0] bg-[#F8FAFC] text-[12px] text-[#64748B]">
              <tr>
                <th className="px-3 py-2.5">Building</th>
                <th className="px-3 py-2.5">Flat</th>
                <th className="px-3 py-2.5">Resident (Fictional)</th>
                <th className="px-3 py-2.5">Type</th>
                <th className="px-3 py-2.5">Occupants</th>
                <th className="px-3 py-2.5">Appliances</th>
                <th className="px-3 py-2.5">Daily kWh</th>
                <th className="px-3 py-2.5">Optimization</th>
                <th className="px-3 py-2.5">Meter</th>
                <th className="px-3 py-2.5 text-right">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0] bg-white">
              {flats.map((f) => (
                <tr key={f.flat_id} className="hover:bg-[#F8FAFC]">
                  <td className="px-3 py-2">{f.building_name}</td>
                  <td className="px-3 py-2 font-mono font-semibold text-[#0F172A]">
                    {f.flat_number}
                  </td>
                  <td className="px-3 py-2">{f.resident_name}</td>
                  <td className="px-3 py-2">{f.flat_type}</td>
                  <td className="px-3 py-2">{f.occupants}</td>
                  <td className="px-3 py-2">
                    {f.appliance_count}{" "}
                    <span className="text-[11px] text-[#64748B]">
                      ({f.flexible_appliance_count} flex)
                    </span>
                  </td>
                  <td className="px-3 py-2 font-mono">{f.daily_kwh.toFixed(2)}</td>
                  <td className="px-3 py-2">
                    {f.optimization_participation ? (
                      <span className="rounded bg-[#ECFDF5] px-2 py-0.5 text-[11px] font-medium text-[#059669]">
                        Opted In
                      </span>
                    ) : (
                      <span className="rounded bg-[#F1F5F9] px-2 py-0.5 text-[11px] text-[#64748B]">
                        Opted Out
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-[12px] text-[#334155]">{f.meter_status}</td>
                  <td className="px-3 py-2 text-right">
                    <button
                      type="button"
                      onClick={() => void openProfile(f.flat_id)}
                      className="rounded-md bg-[#EFF6FF] px-2.5 py-1 text-[12px] font-medium text-[#1D4ED8] hover:bg-[#DBEAFE]"
                    >
                      View Profile
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
