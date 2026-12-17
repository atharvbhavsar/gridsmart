import { useEffect, useRef, useState } from "react";
import { Activity, AlertTriangle, Mail, Pause, Play, Radio, Zap } from "lucide-react";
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
  finalApi,
  type LiveAvailabilityResponse,
  type LiveMonitoringSnapshot,
} from "../../api/finalClient";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";
import {
  Card,
  KpiCard,
  PageHeader,
  PrimaryButton,
  SecondaryButton,
  SectionHeader,
} from "../../components/ui/DesignSystem";
import { useGlobalDate } from "../../context/GlobalDateContext";

export function LiveMonitoringPage() {
  const { selectedDate } = useGlobalDate();
  const [availability, setAvailability] = useState<LiveAvailabilityResponse | null>(null);
  const [snap, setSnap] = useState<LiveMonitoringSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    let active = true;
    void finalApi
      .getLiveAvailability(selectedDate)
      .then((av) => {
        if (!active) return;
        setAvailability(av);
        if (!av.available) return;

        void finalApi.getLiveSnapshot().then((s) => {
          if (active) setSnap(s);
        });
        const ws = new WebSocket(finalApi.liveWsUrl());
        wsRef.current = ws;
        ws.onmessage = (ev) => {
          if (!active) return;
          try {
            const next = JSON.parse(ev.data) as LiveMonitoringSnapshot;
            setSnap(next);
            setError(null);
          } catch {
            /* ignore malformed ws frame */
          }
        };
        ws.onerror = () => {
          if (active) setError("Live WebSocket connection interrupted. Retrying...");
        };
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to check live monitoring availability.");
      });

    return () => {
      active = false;
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [selectedDate]);

  const handleToggle = async () => {
    if (!snap) return;
    setBusyAction("toggle");
    try {
      if (snap.running) {
        await finalApi.stopLive();
      } else {
        await finalApi.startLive();
      }
      setSnap(await finalApi.getLiveSnapshot());
    } finally {
      setBusyAction(null);
    }
  };

  const handleSurge = async () => {
    setBusyAction("surge");
    try {
      await finalApi.triggerLiveSurge(6);
      setSnap(await finalApi.getLiveSnapshot());
    } finally {
      setBusyAction(null);
    }
  };

  if (!availability && !error) {
    return <LoadingState label="Checking live monitoring availability (Asia/Kolkata)..." />;
  }

  if (availability && !availability.available) {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Live Monitoring"
          subtitle={`Current System Time: ${availability.current_datetime_ist} · Selected Date: ${selectedDate}`}
        />
        <Card className="!border-[#FDE68A] !bg-[#FFFBEB]">
          <div className="flex items-start gap-3 text-[#92400E]">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
            <div>
              <h2 className="text-[15px] font-semibold">Live Monitoring Unavailable</h2>
              <p className="mt-1 text-[13.5px]">{availability.message}</p>
            </div>
          </div>
        </Card>
      </div>
    );
  }

  if (!snap && !error) {
    return <LoadingState label="Connecting 200 virtual smart meters via Kafka & WebSockets..." />;
  }

  const diffSign = snap && snap.diff_kw > 0 ? "+" : "";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Live Monitoring"
        subtitle={`Simulated Smart-Meter Data · ${snap?.current_datetime_ist ?? availability?.current_datetime_ist ?? ""} · Live Date: ${snap?.sim_date ?? selectedDate}`}
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 text-[12px] font-medium text-[#475569]">
              <Radio
                className={`h-3.5 w-3.5 ${snap?.running ? "text-[#059669]" : "text-[#94A3B8]"}`}
              />
              <span>
                {snap?.running ? "Live (2s)" : "Paused"} ·{" "}
                {snap?.transport_mode === "kafka" ? "Apache Kafka" : "Stream Buffer"}
              </span>
            </span>
            <SecondaryButton
              onClick={() => void handleToggle()}
              disabled={busyAction !== null}
              className="!h-9 !px-3 !text-[12.5px]"
            >
              {snap?.running ? (
                <>
                  <Pause className="h-3.5 w-3.5" /> Pause
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5" /> Start
                </>
              )}
            </SecondaryButton>
            <PrimaryButton
              onClick={() => void handleSurge()}
              disabled={busyAction !== null}
              className="!h-9 !px-3 !text-[12.5px]"
            >
              <AlertTriangle className="h-3.5 w-3.5" />
              Simulate Unexpected Surge
            </PrimaryButton>
          </div>
        }
      />

      {error && <ErrorBanner title="Live Monitoring" message={error} />}

      {snap && (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Current Electricity Demand"
              value={`${snap.current_kw.toFixed(2)} kW`}
              subtext={`${snap.active_meters} virtual meters active · ${snap.sim_date} ${snap.sim_hour}`}
              icon={Zap}
            />
            <KpiCard
              label="Predicted Electricity Demand"
              value={`${snap.predicted_kw.toFixed(2)} kW`}
              subtext={
                snap.expected_optimized_kw !== null
                  ? `Expected after MILP: ${snap.expected_optimized_kw.toFixed(2)} kW`
                  : "Baseline ML prediction"
              }
              icon={Activity}
            />
            <KpiCard
              label="Demand Deviation"
              value={`${diffSign}${snap.diff_kw.toFixed(2)} kW (${diffSign}${snap.diff_pct.toFixed(1)}%)`}
              subtext={
                snap.is_unexpected_surge ? "Unexpected peak surge detected" : undefined
              }
              icon={AlertTriangle}
              tone={snap.is_unexpected_surge ? "warning" : "success"}
            />
            <KpiCard
              label="Monitoring Time & MILP Status"
              value={snap.monitoring_time}
              subtext={snap.optimization_status}
              icon={Radio}
              tone={snap.is_unexpected_surge ? "warning" : "default"}
            />
          </div>

          <Card>
            <SectionHeader
              title="Current vs Predicted Electricity Demand (Live 2s Updates)"
              subtitle="Simulated smart-meter readings (Dark Navy), ML prediction (Blue), unexpected demand surges (Red), and expected optimized demand (Green)."
            />
            <div className="mt-4 h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={snap.history}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="time_label" tick={{ fontSize: 11, fill: "#64748B" }} />
                  <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
                  <Tooltip />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="predicted_kw"
                    name="Predicted Demand (kW)"
                    stroke="#2563EB"
                    strokeWidth={2}
                    dot={false}
                    isAnimationActive={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="current_kw"
                    name="Current Demand (kW)"
                    stroke="#0F172A"
                    strokeWidth={2.5}
                    dot={false}
                    isAnimationActive={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="unexpected_surge_kw"
                    name="Unexpected Surge (kW)"
                    stroke="#DC2626"
                    strokeWidth={0}
                    dot={{ r: 5, fill: "#DC2626", stroke: "#FFFFFF", strokeWidth: 1.5 }}
                    connectNulls={false}
                    isAnimationActive={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="expected_optimized_kw"
                    name="Expected Optimized (kW)"
                    stroke="#059669"
                    strokeWidth={2}
                    strokeDasharray="5 5"
                    dot={false}
                    connectNulls
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <SectionHeader
                title="Previous vs Newly Optimized Schedules"
                subtitle={
                  snap.last_optimization
                    ? `Expected upcoming peak reduction: ${snap.last_optimization.peak_reduction_kw.toFixed(2)} kW (${snap.last_optimization.peak_reduction_pct.toFixed(1)}%) · ${snap.last_optimization.flats_with_schedule_changes} affected flats`
                    : "Dynamic MILP recommendations appear automatically when unexpected demand exceeds threshold."
                }
              />
              {snap.latest_recommendations.length === 0 ? (
                <p className="mt-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 text-[13px] text-[#64748B]">
                  No dynamic schedule changes required yet.
                </p>
              ) : (
                <div className="mt-3 overflow-x-auto rounded-[8px] border border-[#E2E8F0]">
                  <table className="w-full text-left text-[12.5px]">
                    <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-semibold text-[#64748B]">
                      <tr>
                        <th className="px-3 py-2">Flat</th>
                        <th className="px-3 py-2">Appliance</th>
                        <th className="px-3 py-2">Original</th>
                        <th className="px-3 py-2">Earlier Optimized</th>
                        <th className="px-3 py-2">New Optimized</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E2E8F0] bg-white">
                      {snap.latest_recommendations.slice(0, 10).map((r) => (
                        <tr key={r.request_id}>
                          <td className="px-3 py-2 font-semibold text-[#0A3D6B]">
                            Flat {r.flat_number}
                          </td>
                          <td className="px-3 py-2 text-[#0F172A]">
                            {r.appliance_name} ({r.power_kw.toFixed(2)} kW)
                          </td>
                          <td className="px-3 py-2 font-mono text-[#64748B]">{r.original_time}</td>
                          <td className="px-3 py-2 font-mono text-[#475569]">
                            {r.earlier_optimized_time ?? r.original_time}
                          </td>
                          <td className="px-3 py-2 font-mono font-semibold text-[#059669]">
                            {r.recommended_time}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>

            <Card>
              <div className="flex items-center justify-between">
                <SectionHeader
                  title="Automatic Email Status"
                  subtitle="Triggered automatically after dynamic MILP."
                />
                <Mail className="h-4 w-4 text-[#0A3D6B]" />
              </div>
              {!snap.email_status ? (
                <p className="mt-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 text-[13px] text-[#64748B]">
                  No automatic emails dispatched in this session yet.
                </p>
              ) : (
                <div className="mt-3 space-y-2.5 text-[13px]">
                  <div className="grid grid-cols-3 gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-center">
                    <div>
                      <div className="text-[11px] text-[#64748B]">Sent</div>
                      <div className="text-[16px] font-bold text-[#059669]">
                        {snap.email_status.sent_count}
                      </div>
                    </div>
                    <div>
                      <div className="text-[11px] text-[#64748B]">Duplicates</div>
                      <div className="text-[16px] font-bold text-[#475569]">
                        {snap.email_status.duplicate_count}
                      </div>
                    </div>
                    <div>
                      <div className="text-[11px] text-[#64748B]">Failed</div>
                      <div className="text-[16px] font-bold text-[#DC2626]">
                        {snap.email_status.failed_count}
                      </div>
                    </div>
                  </div>
                  <div className="space-y-1.5 text-[12px]">
                    {snap.email_status.results.slice(0, 5).map((er) => (
                      <div
                        key={er.log_id}
                        className="flex items-center justify-between rounded border border-[#E2E8F0] px-2.5 py-1.5"
                      >
                        <span className="truncate font-mono text-[#334155]">
                          Flat {er.flat_number} → {er.recipient_email}
                        </span>
                        <span
                          className={`ml-2 shrink-0 rounded px-1.5 py-0.5 text-[10.5px] font-medium ${
                            er.status === "submitted_to_smtp"
                              ? "bg-[#ECFDF5] text-[#059669]"
                              : er.status.startsWith("failed")
                                ? "bg-[#FEF2F2] text-[#DC2626]"
                                : "bg-[#F1F5F9] text-[#475569]"
                          }`}
                        >
                          {er.status}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
