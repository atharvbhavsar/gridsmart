import { useEffect, useState } from "react";
import { Award, BarChart3, CheckCircle2, Download, Layers } from "lucide-react";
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
import { finalApi } from "../../api/finalClient";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";
import {
  Card,
  INPUT_CLS,
  KpiCard,
  PageHeader,
  PrimaryButton,
  SecondaryLink,
  SectionHeader,
} from "../../components/ui/DesignSystem";

export function FinalPerformancePage() {
  const [flatNo, setFlatNo] = useState("305");
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async (fid?: string) => {
    setLoading(true);
    setError(null);
    try {
      setData(await finalApi.getModelPerformance(fid));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load model evaluation.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load("305");
  }, []);

  if (loading && !data) return <LoadingState label="Loading building & 200-flat evaluation metrics..." />;
  if (error && !data) return <ErrorBanner title="Metrics unavailable" message={error} onRetry={() => void load(flatNo)} />;
  if (!data) return null;

  const bldM = (data.building_test_metrics ?? {}) as Record<string, number>;
  const naiveM = (data.building_baseline_24h_test_metrics ?? {}) as Record<string, number>;
  const flatAgg = (data.flat_aggregate_test_metrics ?? {}) as Record<string, number>;
  const flatDist = (data.flat_wape_distribution ?? {}) as Record<string, number>;
  const selFlat = (data.selected_flat_evaluation ?? {}) as Record<string, unknown>;
  const splits = (data.dataset_splits ?? {}) as Record<string, unknown>;
  const comp = (data.model_comparison ?? []) as Array<Record<string, unknown>>;
  const hist = (data.training_history ?? []) as Array<Record<string, number>>;
  const samplePreds = (data.sample_test_predictions ?? []) as Array<Record<string, unknown>>;
  const dq = (data.data_quality_summary ?? {}) as Record<string, unknown>;
  const dqMaster = (dq.master_cleaning ?? {}) as Record<string, unknown>;
  const dqMeter = (dq.meter_cleaning ?? {}) as Record<string, unknown>;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Model Performance — Building & All-200-Flat Evaluation"
        subtitle="Chronological 70% / 15% / 15% evaluation across GreenView Residency (zero future-data leakage, zero PII features)."
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Selected Building Model"
          value={String(data.selected_model ?? "xgboost_building")}
          subtext={`Status: ${String(data.training_status)} · Duration: ${String(data.training_duration_seconds)}s`}
          icon={Award}
          tone="success"
        />
        <KpiCard
          label="Building Test WAPE & R²"
          value={`${(bldM.wape_pct ?? 0).toFixed(2)}% WAPE`}
          subtext={`R²: ${(bldM.r2_score ?? 0).toFixed(4)} (variance explained) vs Baseline ${(naiveM.wape_pct ?? 0).toFixed(2)}%`}
          icon={BarChart3}
        />
        <KpiCard
          label="Building Error (RMSE / MAE)"
          value={`${(bldM.rmse_kw ?? 0).toFixed(2)} kW RMSE`}
          subtext={`Avg absolute error (MAE): ${(bldM.mae_kw ?? 0).toFixed(2)} kW · Peak err: ${(bldM.mean_abs_peak_magnitude_error_kw ?? 0).toFixed(2)} kW`}
          icon={CheckCircle2}
        />
        <KpiCard
          label="All 200 Flats Shared Model"
          value={`${(flatAgg.wape_pct ?? 0).toFixed(2)}% Agg WAPE`}
          subtext={`Flat median WAPE: ${flatDist.median ?? 0}% (range ${flatDist.min ?? 0}%–${flatDist.max ?? 0}%)`}
          icon={Layers}
        />
      </div>

      {/* Individual Flat Evaluation Selector */}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SectionHeader
            title="Inspect Individual Flat Held-Out Evaluation Metrics"
            subtitle="Select any flat (101–2010) to inspect its own chronological test evaluation (never substituted with generic building accuracy)."
          />
          <div className="flex items-center gap-3">
            <input
              type="text"
              value={flatNo}
              onChange={(e) => setFlatNo(e.target.value.trim())}
              placeholder="e.g. 305"
              className={`${INPUT_CLS} !w-28 tabular-nums`}
            />
            <PrimaryButton onClick={() => void load(flatNo)}>
              Inspect Flat
            </PrimaryButton>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-[13px] sm:grid-cols-6">
          <div>Flat: <strong className="font-mono">{String(selFlat.flat_number ?? "-")}</strong></div>
          <div>WAPE: <strong className="font-mono">{String(selFlat.wape_pct ?? "-")}%</strong></div>
          <div>MAE: <strong className="font-mono">{String(selFlat.mae_kw ?? "-")} kW</strong></div>
          <div>RMSE: <strong className="font-mono">{String(selFlat.rmse_kw ?? "-")} kW</strong></div>
          <div>R²: <strong className="font-mono">{String(selFlat.r2_score ?? "-")}</strong></div>
          <div>Peak Error: <strong className="font-mono">{String(selFlat.mean_abs_peak_error_kw ?? "-")} kW</strong></div>
        </div>
      </Card>

      {/* Model Comparison & Training Curve */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <SectionHeader
            title="Model Comparison (Validation WAPE %)"
            subtitle={`Chronological split: Train ${String(splits.train_rows ?? 0)}h / Val ${String(splits.validation_rows ?? 0)}h / Test ${String(splits.test_rows ?? 0)}h`}
          />
          <div className="mt-4 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={comp}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="model_name" tick={{ fontSize: 11, fill: "#64748B" }} />
                <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit="%" />
                <Tooltip />
                <Bar dataKey="wape_pct" name="WAPE (%)" fill="#075985" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <SectionHeader
            title="XGBoost Training vs Validation RMSE Curve"
            subtitle="Actual per-boosting-round convergence log recorded during training."
          />
          <div className="mt-4 h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={hist.filter((_, i) => i % 5 === 0 || i === hist.length - 1)}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="round" tick={{ fontSize: 11, fill: "#64748B" }} />
                <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="train_rmse_kw" name="Train RMSE" stroke="#075985" dot={false} />
                <Line type="monotone" dataKey="val_rmse_kw" name="Validation RMSE" stroke="#059669" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Actual vs Predicted Held-Out Building Overlay */}
      <Card>
        <SectionHeader
          title="Held-Out Building Actual vs Predicted Demand (Sample 72h)"
          subtitle={`Bottom-up 200-flat sum reconciliation mean gap: ${String(data.bottom_up_reconciliation_mean_gap_pct ?? 0)}%`}
        />
        <div className="mt-4 h-64 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={samplePreds}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
              <XAxis dataKey="timestamp_start" tickFormatter={(v) => String(v).slice(5, 13)} tick={{ fontSize: 10, fill: "#64748B" }} />
              <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" kW" />
              <Tooltip />
              <Legend />
              <Line type="monotone" dataKey="actual_kw" name="Actual Building (kW)" stroke="#075985" strokeWidth={2} dot={false} />
              <Line type="monotone" dataKey="predicted_kw" name="Predicted Building (kW)" stroke="#059669" strokeWidth={2} strokeDasharray="5 5" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Card>

      {/* Collapsible Data Engineering Pipeline Summary & Downloadable Reports */}
      <details className="rounded-lg border border-[#E2E8F0] bg-white p-4">
        <summary className="cursor-pointer text-[14px] font-semibold text-[#0F172A]">
          Data Engineering Pipeline Summary (Single Raw Workbook → Cleaned &amp; Processed) &amp; Downloads
        </summary>
        <div className="mt-4 grid grid-cols-2 gap-3 text-[12px] sm:grid-cols-4">
          <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
            <div className="text-[#64748B]">Raw / Cleaned 15m Timestamps</div>
            <strong className="font-mono text-[14px]">{String(dqMeter.raw_timestamps ?? 0)} → {String(dqMeter.cleaned_timestamps ?? 0)}</strong>
          </div>
          <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
            <div className="text-[#64748B]">Duplicates / Missing Recovered</div>
            <strong className="font-mono text-[14px]">{String(dqMeter.duplicate_timestamps_resolved ?? 0)} / {String(dqMeter.missing_timestamps_recovered ?? 0)}</strong>
          </div>
          <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
            <div className="text-[#64748B]">Invalid Strings / Negative Fixed</div>
            <strong className="font-mono text-[14px]">{String(dqMeter.invalid_string_cells_remediated ?? 0)} / {String(dqMeter.negative_cells_remediated ?? 0)}</strong>
          </div>
          <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
            <div className="text-[#64748B]">Flats &amp; Appliances Processed</div>
            <strong className="font-mono text-[14px]">{String(dqMaster.flats_count ?? 200)} flats · {String(dqMaster.appliances_count ?? 0)} devices</strong>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap gap-3">
          <SecondaryLink
            href={finalApi.downloadUrl("data_quality", "xlsx")}
            download
            className="!border-[#0369A1] !bg-[#0369A1] !text-white hover:!bg-[#075985]"
          >
            <Download className="h-[18px] w-[18px]" /> Data Quality Report (Excel)
          </SecondaryLink>
          <SecondaryLink href={finalApi.downloadUrl("model_comparison", "csv")} download>
            <Download className="h-[18px] w-[18px]" /> Model Comparison (CSV)
          </SecondaryLink>
          <SecondaryLink href={finalApi.downloadUrl("per_flat_accuracy", "xlsx")} download>
            <Download className="h-[18px] w-[18px]" /> All-200-Flat Accuracy (Excel)
          </SecondaryLink>
        </div>
      </details>
    </div>
  );
}
