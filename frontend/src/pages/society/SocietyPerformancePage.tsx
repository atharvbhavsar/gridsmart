import { useEffect, useState } from "react";
import { Award, BarChart3, CheckCircle2, Layers } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { societyApi } from "../../api/societyClient";
import { Card, KpiCard, PageHeader, SectionHeader } from "../../components/ui/DesignSystem";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";

export function SocietyPerformancePage() {
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await societyApi.getModelPerformance());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load model evaluation.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (loading) return <LoadingState label="Loading GreenView Residency model metrics..." />;
  if (error || !data) {
    return (
      <ErrorBanner
        title="Model evaluation unavailable"
        message={error ?? "Missing evaluation summary."}
        onRetry={() => void load()}
      />
    );
  }

  const testMetrics = (data.society_test_metrics ?? {}) as Record<string, number>;
  const baseline = (data.society_baseline_24h_test_metrics ?? {}) as Record<string, number>;
  const splits = (data.dataset_splits ?? {}) as Record<string, unknown>;
  const comp = (data.model_comparison ?? []) as Array<Record<string, unknown>>;
  const history = (data.training_history ?? []) as Array<Record<string, number>>;
  const bldMetrics = (data.building_test_metrics ?? {}) as Record<string, Record<string, number>>;
  const flatMetrics = (data.flat_shared_test_metrics ?? {}) as Record<string, number>;
  const samplePreds = (data.sample_test_predictions ?? []) as Array<Record<string, unknown>>;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Model Performance — GreenView Residency (Synthetic Evaluation)"
        subtitle="Chronological 70% / 15% / 15% evaluation across society, building (A–D), and shared flat-level models."
      />

      <div className="rounded-lg border border-[#D97706]/40 bg-[#FFFBEB] px-4 py-2.5 text-[13px] text-[#92400E]">
        <strong>Synthetic-Data Evaluation Disclaimer:</strong> {String(data.disclaimer ?? "")}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Selected Society Model"
          value={String(data.selected_model ?? "xgboost_society")}
          subtext={`Test WAPE: ${(testMetrics.wape_pct ?? 0).toFixed(2)}% (vs ${(baseline.wape_pct ?? 0).toFixed(2)}% naive)`}
          icon={Award}
          tone="success"
        />
        <KpiCard
          label="Test RMSE / MAE"
          value={`${(testMetrics.rmse_kw ?? 0).toFixed(2)} kW`}
          subtext={`MAE: ${(testMetrics.mae_kw ?? 0).toFixed(2)} kW · R²: ${(testMetrics.r2_score ?? 0).toFixed(4)}`}
          icon={BarChart3}
        />
        <KpiCard
          label="Peak Magnitude Error"
          value={`${(testMetrics.mean_abs_peak_magnitude_error_kw ?? 0).toFixed(2)} kW`}
          subtext={`Timing error: ${(testMetrics.mean_abs_peak_timing_error_hours ?? 0).toFixed(2)} h`}
          icon={CheckCircle2}
        />
        <KpiCard
          label="Shared Flat Model WAPE"
          value={`${(flatMetrics.wape_pct ?? 0).toFixed(2)}%`}
          subtext={`Chronological split: ${String(splits.train_rows ?? 0)} / ${String(splits.validation_rows ?? 0)} / ${String(splits.test_rows ?? 0)} h`}
          icon={Layers}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <SectionHeader
            title="Candidate Model Comparison (Validation WAPE %)"
            subtitle="Lower WAPE is better across identical 24-hour chronological windows."
          />
          <div className="mt-4 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={comp}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="model_name" tick={{ fontSize: 11, fill: "#64748B" }} />
                <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit="%" />
                <Tooltip />
                <Bar dataKey="wape_pct" name="WAPE (%)" fill="#1D4ED8" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <SectionHeader
            title="XGBoost Training vs Validation RMSE Curve"
            subtitle="Per-round convergence monitoring for overfitting prevention."
          />
          <div className="mt-4 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={history.filter((_, idx) => idx % 5 === 0 || idx === history.length - 1)}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="round" tick={{ fontSize: 11, fill: "#64748B" }} />
                <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="train_rmse_kw" name="Train RMSE" stroke="#1D4ED8" dot={false} />
                <Line type="monotone" dataKey="val_rmse_kw" name="Validation RMSE" stroke="#059669" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Building-Level & Held-Out Overlay */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <SectionHeader
            title="Building-Level Held-Out Evaluation (A, B, C, D)"
            subtitle="Independent 24h evaluation per building (includes building common-area load)."
          />
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[12px] text-[#64748B]">
                <tr>
                  <th className="px-3 py-2">Building</th>
                  <th className="px-3 py-2">WAPE (%)</th>
                  <th className="px-3 py-2">RMSE (kW)</th>
                  <th className="px-3 py-2">MAE (kW)</th>
                  <th className="px-3 py-2">R²</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {Object.entries(bldMetrics).map(([bid, m]) => (
                  <tr key={bid}>
                    <td className="px-3 py-2 font-medium">{bid}</td>
                    <td className="px-3 py-2 font-mono">{(m.wape_pct ?? 0).toFixed(2)}%</td>
                    <td className="px-3 py-2 font-mono">{(m.rmse_kw ?? 0).toFixed(2)}</td>
                    <td className="px-3 py-2 font-mono">{(m.mae_kw ?? 0).toFixed(2)}</td>
                    <td className="px-3 py-2 font-mono">{(m.r2_score ?? 0).toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card>
          <SectionHeader
            title="Held-Out Test Actual vs Predicted (Sample 72h)"
            subtitle="Chronological test window comparing society ground truth vs model forecast."
          />
          <div className="mt-4 h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={samplePreds}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="horizon_step" tick={{ fontSize: 11, fill: "#64748B" }} />
                <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="actual_kw" name="Actual (kW)" stroke="#0F172A" dot={false} />
                <Line type="monotone" dataKey="predicted_kw" name="Predicted (kW)" stroke="#1D4ED8" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>
    </div>
  );
}
