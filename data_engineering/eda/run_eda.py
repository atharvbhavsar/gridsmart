"""Consolidated runner for GridSmart 14-Graph Final EDA Suite."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from data_engineering.eda.appliance_analysis import run_appliance_analysis
from data_engineering.eda.consumption_analysis import run_consumption_analysis
from data_engineering.eda.data_quality_analysis import run_data_quality_analysis
from data_engineering.eda.feature_analysis import run_feature_analysis
from data_engineering.eda.flat_analysis import run_flat_analysis


def run_all_eda() -> dict[str, Any]:
    """Execute all 14 EDA analyses dynamically and write JSON + consolidated Markdown report."""
    root = Path(".")
    raw_xlsx = root / "data/final_building/raw/GridSmart_Final_Raw_Dataset.xlsx"
    proc_dir = root / "data/final_building/processed"
    rep_final = root / "reports/final_building"
    eda_dir = root / "reports/eda"
    graphs_dir = eda_dir / "graphs"
    graphs_dir.mkdir(parents=True, exist_ok=True)

    f1 = run_data_quality_analysis(
        raw_xlsx=raw_xlsx,
        dq_report_path=rep_final / "data_quality_report.json",
        graphs_dir=graphs_dir,
    )
    f2_6 = run_consumption_analysis(
        hourly_building_path=proc_dir / "hourly_building_consumption.parquet",
        graphs_dir=graphs_dir,
    )
    f7_9 = run_flat_analysis(
        flats_path=proc_dir / "flats_master.parquet",
        hourly_flat_path=proc_dir / "hourly_flat_consumption.parquet",
        hourly_building_path=proc_dir / "hourly_building_consumption.parquet",
        graphs_dir=graphs_dir,
    )
    f10_12 = run_appliance_analysis(
        appliances_master_path=proc_dir / "appliances_master.parquet",
        appliance_ops_path=proc_dir / "appliance_consumption.parquet",
        hourly_building_path=proc_dir / "hourly_building_consumption.parquet",
        graphs_dir=graphs_dir,
    )
    f13_14 = run_feature_analysis(
        flats_path=proc_dir / "flats_master.parquet",
        hourly_flat_path=proc_dir / "hourly_flat_consumption.parquet",
        hourly_building_path=proc_dir / "hourly_building_consumption.parquet",
        eval_summary_path=rep_final / "evaluation_summary.json",
        graphs_dir=graphs_dir,
    )

    all_findings = [f1, *f2_6, *f7_9, *f10_12, *f13_14]
    payload = {
        "project": "GridSmart — GreenView Residency (1 Building, 20 Floors, 200 Flats)",
        "provenance": "Synthetic demonstration dataset (raw Excel + cleaned Parquet pipeline)",
        "graph_count": len(all_findings),
        "findings": all_findings,
    }

    findings_path = eda_dir / "eda_findings.json"
    findings_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # Generate consolidated EDA_FINAL_REPORT.md
    lines: list[str] = [
        "# GridSmart — Final Exploratory Data Analysis (EDA) Report",
        "",
        "> **Scope:** GreenView Residency (1 residential building, 20 floors, 200 flats, 2,295 appliances)  ",
        "> **Provenance:** Synthetic demonstration dataset (`GridSmart_Final_Raw_Dataset.xlsx` & cleaned `data/final_building/processed/`)  ",
        "> **Graphs Generated:** 14 high-resolution (300 DPI) PNG charts in `reports/eda/graphs/`",
        "",
        "---",
        "",
    ]

    for item in all_findings:
        rel_png = f"graphs/{Path(item['graph_path']).name}"
        lines.extend(
            [
                f"## Graph {item['graph_id']} — {item['title']}",
                "",
                f"- **Analytical Question:** {item['question']}",
                f"- **Purpose:** {item['purpose']}",
                f"- **Dataset Columns Used:** `{', '.join(item['columns_used'])}`",
                "",
                f"![Graph {item['graph_id']} — {item['title']}]({rel_png})",
                "",
                "### Numerical Findings",
                "",
                "| Metric | Value |",
                "|---|---|",
            ]
        )
        for mk, mv in item["metrics"].items():
            lines.append(f"| `{mk}` | `{mv}` |")
        lines.extend(
            [
                "",
                f"**Interpretation:** {item['interpretation']}",
                "",
                f"**How It Helps GridSmart:** {item['relevance']}",
                "",
                f"**Conclusion:** {item['conclusion']}",
                "",
                "---",
                "",
            ]
        )

    report_path = eda_dir / "EDA_FINAL_REPORT.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return payload


if __name__ == "__main__":
    res = run_all_eda()
    print(f"Generated {res['graph_count']} EDA graphs, eda_findings.json, and EDA_FINAL_REPORT.md")
