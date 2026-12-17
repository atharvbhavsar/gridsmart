import { useState } from "react";
import { Cpu, Edit3, Home, Mail, Phone, Ruler, Save, ShieldCheck, User, X, Zap } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { FinalFlatProfileResponse } from "../../api/finalClient";
import { Card, KpiCard, PrimaryButton, SecondaryButton, SectionHeader } from "../ui/DesignSystem";
import { ApplianceIcon } from "./ApplianceIcon";

export interface EditableApplianceItem {
  device_id: string;
  quantity: number;
  rated_power_kw: number;
  typical_operating_hours: number;
  is_flexible: boolean;
}

export function FlatProfilePanel({
  profile,
  onSaveAppliances,
}: {
  profile: FinalFlatProfileResponse;
  onSaveAppliances?: (appliances: EditableApplianceItem[]) => Promise<void>;
}) {
  const { flat, consumption_summary: cs, forecast_comparison: fc, peer_comparison: pc } = profile;
  const shiftedRecs = profile.optimization_recommendations.filter((r) => r.was_shifted);
  const [editingApps, setEditingApps] = useState(false);
  const [savingApps, setSavingApps] = useState(false);
  const [draftApps, setDraftApps] = useState<Record<string, EditableApplianceItem>>({});

  const startEditApps = () => {
    const init: Record<string, EditableApplianceItem> = {};
    for (const a of profile.appliances) {
      init[a.device_id] = {
        device_id: a.device_id,
        quantity: a.quantity,
        rated_power_kw: a.rated_power_kw,
        typical_operating_hours: a.typical_operating_hours,
        is_flexible: a.is_flexible,
      };
    }
    setDraftApps(init);
    setEditingApps(true);
  };

  const handleSaveApps = async () => {
    if (!onSaveAppliances) return;
    setSavingApps(true);
    try {
      await onSaveAppliances(Object.values(draftApps));
      setEditingApps(false);
    } finally {
      setSavingApps(false);
    }
  };

  const peerRows = [
    { group: `Flat ${flat.flat_number}`, kwh: pc.this_flat_daily_kwh },
    { group: "Previous Day", kwh: pc.previous_day_kwh },
    { group: "Similar Area (±15%)", kwh: pc.similar_size_avg_kwh },
    { group: `Avg ${flat.flat_type}`, kwh: pc.same_flat_type_avg_kwh },
  ];

  const actPeakPt = fc.actual_peak_hour
    ? fc.predictions.find((p) => p.hour === fc.actual_peak_hour)
    : undefined;
  const predPeakPt = fc.predictions.find((p) => p.hour === fc.predicted_peak_hour);

  return (
    <div className="space-y-5">
      {/* Header Identity Cards */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Selected Hour / Daily Energy"
          value={`${cs.daily_kwh.toFixed(2)} kWh`}
          subtext={`Hour ${cs.selected_hour}: ${cs.selected_hour_kw !== null ? `${cs.selected_hour_kw.toFixed(2)} kW` : "N/A"}`}
          icon={Zap}
        />
        <KpiCard
          label="Weekly / Monthly Consumption"
          value={`${cs.weekly_kwh.toFixed(1)} kWh`}
          subtext={`30-day total: ${cs.monthly_kwh.toFixed(1)} kWh`}
          icon={Home}
        />
        <KpiCard
          label="Area Intensity & Max Demand"
          value={`${cs.daily_kwh_per_sqft.toFixed(4)} kWh/sq.ft.`}
          subtext={`Max recorded: ${cs.max_recorded_hourly_kw.toFixed(2)} kW · Avg: ${cs.avg_hourly_kw.toFixed(2)} kW`}
          icon={Ruler}
        />
        <KpiCard
          label="Predicted Daily Peak"
          value={`${cs.predicted_peak_kw.toFixed(2)} kW @ ${cs.predicted_peak_hour}`}
          subtext={
            shiftedRecs.length > 0
              ? `${shiftedRecs.length} appliance schedule change(s)`
              : "No schedule changes required."
          }
          icon={ShieldCheck}
          tone={shiftedRecs.length > 0 ? "warning" : "success"}
        />
      </div>

      {/* Resident Info + Actual vs Predicted 24h Graph */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card>
          <SectionHeader
            title={`Flat ${flat.flat_number} · Resident & House Profile`}
            subtitle="Fictional resident profile & non-dialable demonstration contact placeholders"
          />
          <div className="mt-3 space-y-2 text-[13px] text-[#334155]">
            <div className="flex items-center gap-2">
              <User className="h-4 w-4 text-[#1D4ED8]" />
              <strong>{flat.resident_name}</strong>
            </div>
            <div className="flex items-center gap-2">
              <Phone className="h-4 w-4 text-[#64748B]" />
              <span className="font-mono">{flat.resident_phone_number}</span>
              <span className="rounded bg-[#F1F5F9] px-1.5 py-0.5 text-[10px] text-[#64748B]">
                Dummy Non-Dialable
              </span>
            </div>
            <div className="flex items-center gap-2">
              <Mail className="h-4 w-4 text-[#64748B]" />
              <span className="font-mono text-[12px]">{flat.resident_email_id}</span>
            </div>
            <hr className="border-[#E2E8F0]" />
            <div className="grid grid-cols-2 gap-2 text-[12px]">
              <div>Floor: <strong>{flat.floor_number}</strong></div>
              <div>Type: <strong>{flat.flat_type}</strong></div>
              <div>House Area: <strong>{flat.house_area_sqft} sq.ft.</strong></div>
              <div>Carpet Area: <strong>{flat.carpet_area_sqft} sq.ft.</strong></div>
              <div>Occupants: <strong>{flat.occupants}</strong></div>
              <div>Meter: <strong className="font-mono">{flat.meter_id}</strong></div>
              <div>Meter Status: <strong>{flat.meter_status}</strong></div>
              <div>Sanctioned Load: <strong>{flat.sanctioned_load_kw} kW</strong></div>
              <div>Max Allowed Load: <strong>{flat.maximum_allowed_load_kw} kW</strong></div>
              <div>Connected Load: <strong>{flat.total_connected_load_kw} kW</strong></div>
            </div>
          </div>
        </Card>

        <Card className="lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <SectionHeader
              title="Actual vs Predicted 24-Hour Electricity Demand"
              subtitle={
                fc.has_actuals
                  ? `Exact 24h comparison (${cs.selected_date}) · WAPE: ${fc.wape_pct ?? "-"}% · Peak diff: ${fc.peak_magnitude_diff_kw ?? "-"} kW`
                  : `Future 24h prediction (${cs.selected_date}) · Actual measurements not yet available`
              }
            />
          </div>
          <div className="mt-3 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={fc.predictions}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="hour" tick={{ fontSize: 11, fill: "#64748B" }} />
                <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
                <Tooltip />
                <Legend />
                {fc.has_actuals && (
                  <Line
                    type="monotone"
                    dataKey="actual_kw"
                    name="Actual Demand (kW)"
                    stroke="#075985"
                    strokeWidth={2.5}
                    dot={false}
                  />
                )}
                <Line
                  type="monotone"
                  dataKey="predicted_kw"
                  name="Predicted Demand (kW)"
                  stroke="#059669"
                  strokeWidth={2.5}
                  strokeDasharray="5 5"
                  dot={false}
                />
                {actPeakPt && actPeakPt.actual_kw !== null && (
                  <ReferenceDot
                    x={actPeakPt.hour}
                    y={actPeakPt.actual_kw}
                    r={6}
                    fill="#075985"
                    stroke="#FFFFFF"
                    strokeWidth={2}
                  />
                )}
                {predPeakPt && (
                  <ReferenceDot
                    x={predPeakPt.hour}
                    y={predPeakPt.predicted_kw}
                    r={6}
                    fill="#059669"
                    stroke="#FFFFFF"
                    strokeWidth={2}
                  />
                )}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Historical 30-Day Electricity Consumption Graph */}
      {profile.historical_daily_series.length > 0 && (
        <Card>
          <SectionHeader
            title="Historical Electricity Consumption (Last 30 Days)"
            subtitle="Daily metered energy consumption (kWh) and daily peak power demand (kW) for your flat."
          />
          <div className="mt-3 h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={profile.historical_daily_series}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#64748B" }} minTickGap={16} />
                <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kWh" />
                <Tooltip />
                <Legend />
                <Bar dataKey="daily_kwh" name="Daily Consumption (kWh)" fill="#0A3D6B" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      )}

      {/* Appliance-wise Consumption Bar Chart + Normalized Peer Comparison */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <SectionHeader
            title="Simulated Appliance-Wise Consumption Breakdown"
            subtitle="Distinct from metered total; shows modeled share of daily energy (kWh) per appliance."
          />
          <div className="mt-3 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart layout="vertical" data={profile.appliance_breakdown.slice(0, 8)} margin={{ left: 30 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis type="number" unit=" kWh" tick={{ fontSize: 11, fill: "#64748B" }} />
                <YAxis type="category" dataKey="appliance_name" width={115} tick={{ fontSize: 11, fill: "#334155" }} />
                <Tooltip formatter={(val: number, _n, props) => [`${val} kWh (${props.payload.share_pct}%)`, "Simulated Energy"]} />
                <Bar dataKey="simulated_kwh" name="Daily Energy (kWh)" fill="#075985" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <SectionHeader
            title="Normalized Peer & Historical Consumption Comparison"
            subtitle="Compare daily consumption against similar-sized flats (±15% sq.ft.), same flat type, and prior day."
          />
          <div className="mt-3 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={peerRows}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="group" tick={{ fontSize: 11, fill: "#64748B" }} />
                <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kWh" />
                <Tooltip />
                <Bar dataKey="kwh" name="Daily Energy (kWh)" fill="#059669" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Before/After Demand & Changed Recommendations Only */}
      <Card>
        <SectionHeader
          title="Appliance Schedule Recommendations"
          subtitle="Displays only appliances whose operating time changed after peak optimization."
        />
        {shiftedRecs.length === 0 ? (
          <p className="mt-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 text-[13px] font-medium text-[#475569]">
            No schedule changes required.
          </p>
        ) : (
          <div className="mt-3 grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="space-y-2">
              {shiftedRecs.map((rec) => (
                <div
                  key={rec.request_id}
                  className="rounded-lg border border-[#A7F3D0] bg-[#ECFDF5] p-3 text-[12px]"
                >
                  <div className="flex items-center justify-between gap-2 font-semibold text-[#0F172A]">
                    <span className="inline-flex items-center gap-2">
                      <ApplianceIcon name={rec.appliance_name} category={rec.category} active size="sm" />
                      <span>{rec.appliance_name} ({rec.power_kw} kW)</span>
                    </span>
                    <span className="text-[#059669]">{rec.constraint_status}</span>
                  </div>
                  <div className="mt-1 text-[#334155]">
                    Original: <span className="font-mono">{rec.original_time}</span> →{" "}
                    Recommended: <strong className="font-mono text-[#059669]">{rec.recommended_time}</strong>
                  </div>
                  <div className="mt-0.5 text-[#64748B]">
                    Duration: {rec.required_duration_hours} h · Required: {rec.required_energy_kwh} kWh · Delivered: {rec.delivered_energy_kwh} kWh
                  </div>
                </div>
              ))}
            </div>
            {profile.before_after_series.length > 0 && (
              <div className="h-52 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={profile.before_after_series}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="hour" tick={{ fontSize: 10, fill: "#64748B" }} />
                    <YAxis tick={{ fontSize: 10, fill: "#64748B" }} unit=" kW" />
                    <Tooltip />
                    <Legend />
                    <Line type="monotone" dataKey="before_kw" name="Before (kW)" stroke="#D97706" strokeWidth={2} dot={false} />
                    <Line type="monotone" dataKey="after_kw" name="After (kW)" stroke="#059669" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        )}
      </Card>

      {/* Registered Appliances Table */}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <SectionHeader
            title={`Registered Appliance Inventory (${profile.appliances.length})`}
            subtitle={`Operating status evaluated at ${cs.selected_hour}; non-flexible essential appliances remain protected.`}
          />
          <div className="flex items-center gap-2">
            {onSaveAppliances && !editingApps && (
              <SecondaryButton onClick={startEditApps} className="!h-8 !px-3 !text-[12px]">
                <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                Edit Appliances
              </SecondaryButton>
            )}
            {editingApps && (
              <>
                <PrimaryButton
                  onClick={() => void handleSaveApps()}
                  disabled={savingApps}
                  className="!h-8 !px-3 !text-[12px]"
                >
                  <Save className="h-3.5 w-3.5" aria-hidden="true" />
                  {savingApps ? "Saving..." : "Save Inventory"}
                </PrimaryButton>
                <SecondaryButton
                  onClick={() => setEditingApps(false)}
                  disabled={savingApps}
                  className="!h-8 !px-3 !text-[12px]"
                >
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                  Cancel
                </SecondaryButton>
              </>
            )}
            <Cpu className="h-5 w-5 text-[#1D4ED8]" />
          </div>
        </div>
        <div className="mt-4 overflow-x-auto rounded-[8px] border border-[#E2E8F0]">
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[12px] font-semibold text-[#64748B]">
              <tr>
                <th className="px-4 py-2.5">Appliance</th>
                <th className="px-4 py-2.5 text-right">Qty</th>
                <th className="px-4 py-2.5 text-right">Rated (kW)</th>
                <th className="px-4 py-2.5">Status @ {cs.selected_hour}</th>
                <th className="px-4 py-2.5 text-right">Duration</th>
                <th className="px-4 py-2.5 text-right">Energy (kWh)</th>
                <th className="px-4 py-2.5">Type</th>
                <th className="px-4 py-2.5">Eligibility</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0] bg-white">
              {profile.appliances.map((a) => {
                const draft = draftApps[a.device_id];
                return (
                  <tr key={a.device_id} className="transition-colors duration-150 hover:bg-[#F8FAFC]">
                    <td className="px-4 py-2.5 font-medium text-[#0F172A]">
                      <span className="inline-flex items-center gap-2.5">
                        <ApplianceIcon name={a.appliance_name} category={a.category} active={a.active_at_selected_hour} size="sm" />
                        <span>{a.appliance_name}</span>
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-[#475569]">
                      {editingApps && draft ? (
                        <input
                          type="number"
                          min={1}
                          max={20}
                          value={draft.quantity}
                          onChange={(e) =>
                            setDraftApps((prev) => ({
                              ...prev,
                              [a.device_id]: { ...draft, quantity: Number(e.target.value) || 1 },
                            }))
                          }
                          className="h-7 w-16 rounded border border-[#CBD5E1] px-2 text-right text-[12px]"
                        />
                      ) : (
                        a.quantity
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-[#0F172A]">
                      {editingApps && draft ? (
                        <input
                          type="number"
                          step="0.05"
                          min={0.01}
                          max={25}
                          value={draft.rated_power_kw}
                          onChange={(e) =>
                            setDraftApps((prev) => ({
                              ...prev,
                              [a.device_id]: {
                                ...draft,
                                rated_power_kw: Number(e.target.value) || 0.1,
                              },
                            }))
                          }
                          className="h-7 w-20 rounded border border-[#CBD5E1] px-2 text-right text-[12px]"
                        />
                      ) : (
                        a.rated_power_kw.toFixed(2)
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      {a.active_at_selected_hour ? (
                        <span className="rounded-[6px] bg-[#E0F2FE] px-2 py-0.5 text-[11px] font-medium text-[#075985]">ON</span>
                      ) : (
                        <span className="rounded-[6px] bg-[#F4F7FB] px-2 py-0.5 text-[11px] text-[#64748B]">Standby</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-[#475569]">
                      {editingApps && draft ? (
                        <input
                          type="number"
                          step="0.5"
                          min={0.5}
                          max={24}
                          value={draft.typical_operating_hours}
                          onChange={(e) =>
                            setDraftApps((prev) => ({
                              ...prev,
                              [a.device_id]: {
                                ...draft,
                                typical_operating_hours: Number(e.target.value) || 1,
                              },
                            }))
                          }
                          className="h-7 w-16 rounded border border-[#CBD5E1] px-2 text-right text-[12px]"
                        />
                      ) : (
                        `${a.typical_operating_hours} h`
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-[#0F172A]">{a.simulated_daily_kwh.toFixed(2)}</td>
                    <td className="px-4 py-2.5 text-[#475569]">
                      {editingApps && draft ? (
                        <select
                          value={draft.is_flexible ? "flexible" : "essential"}
                          onChange={(e) =>
                            setDraftApps((prev) => ({
                              ...prev,
                              [a.device_id]: {
                                ...draft,
                                is_flexible: e.target.value === "flexible",
                              },
                            }))
                          }
                          className="h-7 rounded border border-[#CBD5E1] bg-white px-2 text-[12px]"
                        >
                          <option value="flexible">Flexible</option>
                          <option value="essential">Essential</option>
                        </select>
                      ) : a.is_flexible ? (
                        "Flexible"
                      ) : (
                        "Essential"
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      {a.is_flexible ? (
                        <span className="rounded-[6px] bg-[#ECFDF5] px-2 py-0.5 text-[11px] font-medium text-[#059669]">
                          Flexible (Eligible)
                        </span>
                      ) : (
                        <span className="rounded-[6px] bg-[#F1F5F9] px-2 py-0.5 text-[11px] text-[#475569]">
                          Protected Essential
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Previous Optimization Recommendations & Notification History */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <SectionHeader
            title="Previous Optimization Recommendations"
            subtitle="History of appliance schedule recommendations generated for this flat."
          />
          {profile.previous_recommendations.length === 0 ? (
            <p className="mt-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 text-[13px] text-[#64748B]">
              No previous optimization recommendations recorded for this flat yet.
            </p>
          ) : (
            <div className="mt-3 overflow-x-auto rounded-[8px] border border-[#E2E8F0]">
              <table className="w-full text-left text-[12px]">
                <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-semibold text-[#64748B]">
                  <tr>
                    <th className="px-3 py-2">Date</th>
                    <th className="px-3 py-2">Appliance</th>
                    <th className="px-3 py-2">Original</th>
                    <th className="px-3 py-2">Recommended</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0] bg-white">
                  {profile.previous_recommendations.slice(0, 10).map((pr, idx) => (
                    <tr key={`${pr.optimization_id}-${pr.appliance_name}-${idx}`}>
                      <td className="px-3 py-2 font-mono text-[#475569]">{pr.forecast_date}</td>
                      <td className="px-3 py-2 font-medium text-[#0F172A]">{pr.appliance_name}</td>
                      <td className="px-3 py-2 font-mono text-[#64748B]">{pr.original_time}</td>
                      <td className="px-3 py-2 font-mono font-semibold text-[#059669]">{pr.recommended_time}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card>
          <SectionHeader
            title="Notification History"
            subtitle="Email notifications sent for this flat's schedule updates."
          />
          {profile.notification_history.length === 0 ? (
            <p className="mt-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 text-[13px] text-[#64748B]">
              No email notifications recorded for this flat yet.
            </p>
          ) : (
            <div className="mt-3 overflow-x-auto rounded-[8px] border border-[#E2E8F0]">
              <table className="w-full text-left text-[12px]">
                <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-semibold text-[#64748B]">
                  <tr>
                    <th className="px-3 py-2">Time (UTC)</th>
                    <th className="px-3 py-2">Appliance</th>
                    <th className="px-3 py-2">Recipient</th>
                    <th className="px-3 py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0] bg-white">
                  {profile.notification_history.slice(0, 10).map((nl) => (
                    <tr key={nl.log_id}>
                      <td className="px-3 py-2 font-mono text-[#475569]">
                        {String(nl.timestamp_utc).slice(0, 16).replace("T", " ")}
                      </td>
                      <td className="px-3 py-2 font-medium text-[#0F172A]">{nl.appliance_name}</td>
                      <td className="px-3 py-2 font-mono text-[#64748B]">{nl.recipient_email}</td>
                      <td className="px-3 py-2">
                        <span className="rounded bg-[#ECFDF5] px-2 py-0.5 text-[11px] font-medium text-[#059669]">
                          {nl.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
