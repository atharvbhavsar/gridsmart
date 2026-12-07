import { useEffect, useState } from "react";
import { CheckCircle2, Download, FileSpreadsheet, ShieldAlert } from "lucide-react";
import { societyApi } from "../../api/societyClient";
import { Card, KpiCard, PageHeader, SectionHeader } from "../../components/ui/DesignSystem";
import { ErrorBanner, LoadingState } from "../../components/StatePanel";

export function SocietyReportsPage() {
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await societyApi.getReports());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load society reports.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (loading) return <LoadingState label="Loading GreenView Residency reports & data quality..." />;
  if (error || !data) {
    return <ErrorBanner title="Reports unavailable" message={error ?? "Error"} onRetry={() => void load()} />;
  }

  const dq = (data.data_quality ?? {}) as Record<string, unknown>;
  const master = (dq.master_data_cleaning ?? {}) as Record<string, unknown>;
  const meter = (dq.meter_readings_cleaning ?? {}) as Record<string, unknown>;
  const agg = (dq.aggregations ?? {}) as Record<string, unknown>;
  const defects = (meter.defects_detected_and_remediated ?? {}) as Record<string, number>;
  const downloads = (data.available_downloads ?? []) as Array<{ id: string; label: string }>;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Results & Reports — GreenView Residency"
        subtitle="Data quality audit, flat-to-society reconciliation checks, and Excel/CSV report exports."
      />

      <div className="rounded-lg border border-[#E2E8F0] bg-[#EFF6FF] px-4 py-2.5 text-[13px] text-[#1E40AF]">
        <strong>Synthetic Data Disclaimer:</strong> {String(data.disclaimer ?? "")}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Raw Meter Rows Ingested"
          value={Number(meter.total_raw_rows ?? 0).toLocaleString()}
          subtext={`${String(meter.raw_workbooks_processed ?? 0)} monthly Excel workbooks`}
          icon={FileSpreadsheet}
        />
        <KpiCard
          label="Cleaned Meter Rows"
          value={Number(meter.total_cleaned_rows ?? 0).toLocaleString()}
          subtext={`${Number(meter.total_rejected_rows ?? 0).toLocaleString()} duplicates/invalid rejected`}
          icon={CheckCircle2}
          tone="success"
        />
        <KpiCard
          label="Master Integrity"
          value={`${String(master.flats_count ?? 200)} Flats · ${String(master.appliances_count ?? 0)} Devices`}
          subtext={`Category spellings fixed: ${String(master.appliance_categories_standardized ?? 0)}`}
          icon={ShieldAlert}
        />
        <KpiCard
          label="Reconciliation Max Diff"
          value={`${Number(agg.flat_to_building_to_society_max_diff_kw ?? 0).toFixed(6)} kW`}
          subtext="Society = Flats + Common Area verified"
          icon={CheckCircle2}
          tone="success"
        />
      </div>

      <Card>
        <SectionHeader
          title="Detected & Remediated Raw-Data Defects (Synthetic QA Audit)"
          subtitle="All raw Excel files remain unmodified; cleaning runs causally and logs rejected records."
        />
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {Object.entries(defects).map(([k, v]) => (
            <div key={k} className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3">
              <div className="text-[12px] text-[#64748B]">{k.replace(/_/g, " ")}</div>
              <div className="mt-1 font-mono text-[16px] font-semibold text-[#0F172A]">
                {Number(v).toLocaleString()}
              </div>
            </div>
          ))}
        </div>
      </Card>

      <Card>
        <SectionHeader
          title="Downloadable Reports (CSV & Microsoft Excel .xlsx)"
          subtitle="Export society, building, flat, appliance, model accuracy, and optimization recommendation reports."
        />
        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
          {downloads.map((d) => (
            <div
              key={d.id}
              className="flex items-center justify-between rounded-lg border border-[#E2E8F0] bg-white px-4 py-3"
            >
              <span className="text-[13px] font-medium text-[#0F172A]">{d.label}</span>
              <div className="flex items-center gap-2">
                <a
                  href={societyApi.downloadReportUrl(d.id, "csv")}
                  download
                  className="inline-flex items-center gap-1 rounded-md border border-[#E2E8F0] px-2.5 py-1 text-[12px] font-medium text-[#334155] hover:bg-[#F8FAFC]"
                >
                  <Download className="h-3.5 w-3.5" />
                  CSV
                </a>
                <a
                  href={societyApi.downloadReportUrl(d.id, "xlsx")}
                  download
                  className="inline-flex items-center gap-1 rounded-md bg-[#1D4ED8] px-2.5 py-1 text-[12px] font-medium text-white hover:bg-[#1E40AF]"
                >
                  <Download className="h-3.5 w-3.5" />
                  Excel
                </a>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
