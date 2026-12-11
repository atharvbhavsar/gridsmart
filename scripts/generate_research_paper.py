"""Generate GridSmart_Research_Paper.docx and its System Architecture diagram."""

from __future__ import annotations

from pathlib import Path

import matplotlib.patches as patches
import matplotlib.pyplot as plt
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
ARCH_IMG = ROOT / "reports" / "final_building" / "system_architecture_diagram.png"
OUT_DOCX = ROOT / "GridSmart_Research_Paper.docx"


def build_architecture_diagram() -> Path:
    ARCH_IMG.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(11.5, 6.2), dpi=220)
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 7)
    ax.axis("off")
    fig.patch.set_facecolor("#F8FAFC")

    ax.text(
        6.0,
        6.62,
        "GridSmart End-to-End System Architecture (GreenView Residency — 200 Flats)",
        ha="center",
        va="center",
        fontsize=13.5,
        fontweight="bold",
        color="#0F172A",
    )

    layers = [
        {
            "x": 0.4,
            "y": 1.1,
            "w": 2.55,
            "h": 5.0,
            "title": "1. Data & Causal\nCleaning Layer",
            "color": "#E0F2FE",
            "edge": "#0369A1",
            "items": [
                "Raw Smart-Meter Excel\n(84,670 x 15-min rows)",
                "Causal Remediation\n(884 defects fixed,\nzero future leakage)",
                "6 Clean Parquet Tables\n+ Cleaned Workbook",
                "4,233,600 Flat-Hours\n21,168 Building-Hours",
            ],
        },
        {
            "x": 3.3,
            "y": 1.1,
            "w": 2.55,
            "h": 5.0,
            "title": "2. ML Forecasting\nLayer",
            "color": "#ECFDF5",
            "edge": "#059669",
            "items": [
                "Chronological 70/15/15\nTrain / Val / Test Split",
                "Non-PII Lag & Cyclical\nFeatures (1h, 24h, 168h)",
                "Random Forest Building\n(R² = 0.9772, WAPE 5.51%)",
                "Shared 200-Flat Model\n(3.65% reconciliation gap)",
            ],
        },
        {
            "x": 6.2,
            "y": 1.1,
            "w": 2.55,
            "h": 5.0,
            "title": "3. MILP Peak\nOptimization Layer",
            "color": "#EFF6FF",
            "edge": "#1D4ED8",
            "items": [
                "Separate Fixed Base vs.\nFlexible Appliance Load",
                "PuLP + HiGHS Solver\nObjective: Minimize P_max",
                "Constraints: Energy 100%,\nContiguity & Flat Cap",
                "Verified: 523.8 -> 319.1 kW\n(-39.09%, 156 shifted)",
            ],
        },
        {
            "x": 9.1,
            "y": 1.1,
            "w": 2.55,
            "h": 5.0,
            "title": "4. Serving, UI &\nNotification Layer",
            "color": "#F0F9FF",
            "edge": "#075985",
            "items": [
                "FastAPI REST Backend\n(/forecasts, /optimize)",
                "React + TS Dashboard\n(20x10 Grid & Timeline)",
                "Formal PDF Reports\n(Forecast & Schedules)",
                "Per-Flat HTML SMTP\nEmail Notifications",
            ],
        },
    ]

    for idx, layer in enumerate(layers):
        box = patches.FancyBboxPatch(
            (layer["x"], layer["y"]),
            layer["w"],
            layer["h"],
            boxstyle="round,pad=0.08,rounding_size=0.14",
            linewidth=1.8,
            edgecolor=layer["edge"],
            facecolor=layer["color"],
        )
        ax.add_patch(box)

        hdr = patches.FancyBboxPatch(
            (layer["x"] + 0.08, layer["y"] + layer["h"] - 0.85),
            layer["w"] - 0.16,
            0.75,
            boxstyle="round,pad=0.04,rounding_size=0.1",
            linewidth=0,
            facecolor=layer["edge"],
        )
        ax.add_patch(hdr)
        ax.text(
            layer["x"] + layer["w"] / 2,
            layer["y"] + layer["h"] - 0.47,
            layer["title"],
            ha="center",
            va="center",
            fontsize=10,
            fontweight="bold",
            color="#FFFFFF",
        )

        for j, item in enumerate(layer["items"]):
            iy = layer["y"] + layer["h"] - 1.5 - j * 0.96
            sub = patches.FancyBboxPatch(
                (layer["x"] + 0.14, iy - 0.34),
                layer["w"] - 0.28,
                0.76,
                boxstyle="round,pad=0.03,rounding_size=0.08",
                linewidth=0.9,
                edgecolor="#CBD5E1",
                facecolor="#FFFFFF",
            )
            ax.add_patch(sub)
            ax.text(
                layer["x"] + layer["w"] / 2,
                iy + 0.04,
                item,
                ha="center",
                va="center",
                fontsize=8.2,
                color="#1E293B",
            )

        if idx < len(layers) - 1:
            ax.annotate(
                "",
                xy=(layers[idx + 1]["x"] - 0.06, 3.6),
                xytext=(layer["x"] + layer["w"] + 0.06, 3.6),
                arrowprops=dict(arrowstyle="->,head_width=0.35,head_length=0.35", lw=2.2, color="#075985"),
            )

    ax.text(
        6.0,
        0.48,
        "End-to-End Automated Verification: pytest Unit Suite + Playwright Live Browser E2E + 14-Graph EDA Pipeline",
        ha="center",
        va="center",
        fontsize=9,
        fontstyle="italic",
        color="#475569",
    )

    fig.tight_layout()
    fig.savefig(ARCH_IMG, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return ARCH_IMG


def _set_cell_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tc_pr.append(shd)


def _add_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10 if level == 1 else 6)
    p.paragraph_format.space_after = Pt(4 if level == 1 else 2)
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    run.font.name = "Times New Roman"
    run.bold = True
    if level == 1:
        run.font.size = Pt(12)
        run.font.color.rgb = RGBColor(7, 89, 133)  # #075985
    else:
        run.font.size = Pt(10.5)
        run.font.color.rgb = RGBColor(15, 23, 42)


def _add_body(doc: Document, text: str, bold_prefix: str | None = None, space_after: float = 4.5) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.font.name = "Times New Roman"
        rb.font.size = Pt(10)
        rb.bold = True
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(10)


def _add_bullet(doc: Document, bold_prefix: str, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2.5)
    p.paragraph_format.line_spacing = 1.12
    rb = p.add_run(bold_prefix)
    rb.font.name = "Times New Roman"
    rb.font.size = Pt(10)
    rb.bold = True
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(10)


def _add_formula(doc: Document, eq_text: str, eq_label: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(3)
    r1 = p.add_run(eq_text)
    r1.font.name = "Cambria Math"
    r1.font.size = Pt(10)
    r1.italic = True
    r2 = p.add_run(f"      ({eq_label})")
    r2.font.name = "Times New Roman"
    r2.font.size = Pt(9.5)


def _add_figure(doc: Document, img_path: Path, caption: str, width_in: float = 6.5) -> None:
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(5)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(str(img_path), width=Inches(width_in))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(6)
    rc = p_cap.add_run(caption)
    rc.font.name = "Times New Roman"
    rc.font.size = Pt(9)
    rc.italic = True
    rc.font.color.rgb = RGBColor(51, 65, 85)


def _add_two_figures(
    doc: Document,
    img1: Path,
    img2: Path,
    caption: str,
    width_each: float = 3.25,
) -> None:
    tbl = doc.add_table(rows=1, cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for col_idx, path in enumerate((img1, img2)):
        cell = tbl.rows[0].cells[col_idx]
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(str(path), width=Inches(width_each))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(2)
    p_cap.paragraph_format.space_after = Pt(6)
    rc = p_cap.add_run(caption)
    rc.font.name = "Times New Roman"
    rc.font.size = Pt(9)
    rc.italic = True
    rc.font.color.rgb = RGBColor(51, 65, 85)


def _add_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.style = "Table Grid"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for c_idx, h in enumerate(headers):
        cell = tbl.rows[0].cells[c_idx]
        _set_cell_shading(cell, "075985")
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(h)
        r.font.name = "Times New Roman"
        r.font.size = Pt(9)
        r.bold = True
        r.font.color.rgb = RGBColor(255, 255, 255)

    for r_idx, row in enumerate(rows):
        bg = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
        for c_idx, val in enumerate(row):
            cell = tbl.rows[r_idx + 1].cells[c_idx]
            _set_cell_shading(cell, bg)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(val)
            r.font.name = "Times New Roman"
            r.font.size = Pt(9)
            if r_idx == 0 and headers[0] == "Rank":
                r.bold = True
    p_sp = doc.add_paragraph()
    p_sp.paragraph_format.space_before = Pt(0)
    p_sp.paragraph_format.space_after = Pt(4)


def build_paper() -> Path:
    arch_img = build_architecture_diagram()
    doc = Document()

    sec = doc.sections[0]
    sec.page_width = Inches(8.27)
    sec.page_height = Inches(11.69)
    sec.left_margin = Inches(0.65)
    sec.right_margin = Inches(0.65)
    sec.top_margin = Inches(0.60)
    sec.bottom_margin = Inches(0.60)

    # Title
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_after = Pt(4)
    rt = p_title.add_run(
        "GridSmart: AI-Driven Electricity Demand Forecasting and MILP Peak Load Optimization for Multi-Unit Residential Buildings"
    )
    rt.font.name = "Times New Roman"
    rt.font.size = Pt(17)
    rt.bold = True
    rt.font.color.rgb = RGBColor(15, 23, 42)

    # Authors
    p_auth = doc.add_paragraph()
    p_auth.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_auth.paragraph_format.space_after = Pt(8)
    ra = p_auth.add_run(
        "Atharv Bhavsar, [Co-Author 2], [Co-Author 3], [Co-Author 4]\n"
        "Dept. of Information Technology, Vishwakarma Institute of Technology, Pune\n"
        "atharvbhavsar99@gmail.com  |  [coauthor2@vit.edu]  |  [coauthor3@vit.edu]  |  [coauthor4@vit.edu]"
    )
    ra.font.name = "Times New Roman"
    ra.font.size = Pt(9.5)
    ra.font.color.rgb = RGBColor(51, 65, 85)

    # Abstract
    _add_body(
        doc,
        "Rapid urbanization and the growing adoption of high-wattage residential appliances—such as electric vehicle (EV) chargers, water heaters, and air conditioners—have intensified peak electricity demand stress in multi-unit apartment complexes. Conventional residential metering infrastructures operate passively without day-ahead forecasting or coordinated appliance scheduling, producing sharp evening demand peaks that overload distribution transformers while leaving overnight capacity underutilized. This paper presents GridSmart, an end-to-end energy management platform combining causal smart-meter data engineering, recursive machine learning forecasting, and Mixed-Integer Linear Programming (MILP) peak shaving for GreenView Residency, a 20-floor, 200-flat residential building (2,295 registered appliances across 882 days / 84,672 15-minute intervals). First, a causal cleaning pipeline eliminates 884 raw meter and inventory defects without future-data leakage. Second, recursive 24-hour forecasting models trained on chronological splits using lag, rolling, cyclical calendar, and non-PII flat structural features predict building and per-flat hourly loads. On the held-out test split, the Random Forest building model achieves R² = 0.9772, MAE = 11.87 kW, and WAPE = 5.51%, outperforming a 24-hour seasonal naive baseline (MAE = 18.74 kW, R² = 0.9322). Third, a PuLP/HiGHS MILP optimizer separates fixed background demand from eligible flexible appliances and reschedules shiftable loads within resident availability windows and per-flat capacity limits to minimize peak demand (P_max). Evaluated on 2026-05-15, MILP optimization reduced building peak demand from 523.80 kW to 319.07 kW (a 39.09% reduction) while rescheduling 156 appliances and conserving 100% of required daily energy. A FastAPI backend, React TypeScript dashboard, formal PDF reports, and automated per-flat SMTP email alerts complete the system.",
        bold_prefix="Abstract— ",
        space_after=4,
    )
    _add_body(
        doc,
        "Smart Grid, Electricity Demand Forecasting, Random Forest, Mixed-Integer Linear Programming (MILP), Peak Load Shaving, Residential Energy Management.",
        bold_prefix="Keywords: ",
        space_after=8,
    )

    # I. INTRODUCTION
    _add_heading(doc, "I. INTRODUCTION")
    _add_body(
        doc,
        "Urban residential buildings are experiencing a structural shift in electricity consumption profiles due to higher appliance ownership, air conditioning penetration, electric water heating, and home EV charging. While average daily consumption grows steadily, the primary operational bottleneck arises during coincident evening occupancy hours (18:00–22:00), when hundreds of flats operate heavy loads simultaneously. In GreenView Residency (200 flats across 20 floors), average hourly demand drops to 83.97 kW at 02:00 but surges to 400.04 kW at 20:00 (a 4.76x peak-to-trough ratio), with an observed historical peak of 546.90 kW.",
    )
    _add_body(
        doc,
        "Traditional building electricity systems remain largely passive: meters record cumulative kWh solely for monthly billing, offering neither day-ahead peak visibility nor cross-flat appliance coordination. Static load-shedding schemes cannot distinguish essential comfort appliances (lighting, fans, refrigerators, cooling) from deferrable appliances (washing machines, water heaters, dishwashers, EV chargers), risking resident discomfort or interrupted wash cycles.",
    )
    _add_body(
        doc,
        "GridSmart addresses this gap through an integrated pipeline: (1) causal smart-meter data cleaning, (2) 14-graph exploratory demand analysis, (3) leakage-free recursive 24-hour Machine Learning demand forecasting at both building and 200-flat granularity, (4) pure peak-minimization MILP scheduling (Minimize P_max) using PuLP and HiGHS, and (5) an interactive web dashboard paired with automated PDF reports and personalized per-flat HTML email notifications.",
    )

    # II. LITERATURE SURVEY
    _add_heading(doc, "II. LITERATURE SURVEY")
    _add_body(
        doc,
        "Prior smart-grid research spans four complementary pillars that inform GridSmart's design:",
    )
    _add_bullet(
        doc,
        "Smart-Meter Data Quality & Causal Cleaning: ",
        "Studies on Advanced Metering Infrastructure (AMI) show that raw meter logs routinely contain dropped timestamps, sensor error tokens, negative glitches, and isolated spikes. Causal forward-fill imputation and strict chronological processing are essential to avoid target leakage prior to forecasting [1], [2].",
    )
    _add_bullet(
        doc,
        "Short-Term Residential Load Forecasting: ",
        "Tree-based ensembles—specifically Random Forest [1] and XGBoost [2]—consistently outperform linear and naive persistence baselines on residential load curves by capturing non-linear interactions between historical lags (1h, 24h, 168h), rolling means, and cyclical calendar encodings [5], [6].",
    )
    _add_bullet(
        doc,
        "MILP-Based Demand-Side Management: ",
        "Mixed-Integer Linear Programming (via PuLP [3] and HiGHS [4]) is widely favored for appliance scheduling because binary variables model on/off states, non-interruptible cycle contiguity, resident availability windows, and flat capacity limits [7].",
    )
    _add_bullet(
        doc,
        "Building-Wide vs. Uncoordinated Scheduling: ",
        "Multi-dwelling optimization research demonstrates that coordinating flexible appliances jointly across all flats prevents rebound peaks (shifting congestion from one evening hour to another) and maximizes transformer-level peak reduction [8].",
    )

    # III. EXISTING SYSTEM
    _add_heading(doc, "III. EXISTING SYSTEM")
    _add_heading(doc, "A. Overview of Traditional Residential Demand Management", level=2)
    _add_body(
        doc,
        "Conventional multi-unit apartment complexes depend on passive smart meters or electromechanical sub-meters read periodically for billing. Residents run high-power appliances independently based on personal routine, while facility operators rely on oversized transformers or reactive circuit trips rather than predictive scheduling.",
    )
    _add_heading(doc, "B. Problems in the Current Situation", level=2)
    _add_body(
        doc,
        "Analysis of raw smart-meter data across 882 days revealed severe data quality defects (missing readings, invalid sensor strings, negative values, duplicate timestamps) alongside extreme temporal imbalance: flexible appliances average 84.14 kW during evening peak hours (18:00–22:00) compared with only 3.63 kW overnight (00:00–05:00).",
    )
    _add_heading(doc, "C. Weaknesses of the Existing System", level=2)
    _add_bullet(doc, "No Automated Data Hygiene: ", "Raw meter exports break forecasting models if sensor faults are not causally remediated.")
    _add_bullet(doc, "Zero Predictive Visibility: ", "Operators cannot anticipate next-day peak magnitude or timing before overload occurs.")
    _add_bullet(doc, "No Cross-Flat Coordination: ", "Unscheduled simultaneous appliance runs drive steep evening peaks.")
    _add_bullet(doc, "No Resident Feedback Loop: ", "Residents receive no actionable schedule guidance to participate in peak reduction.")

    _add_two_figures(
        doc,
        ROOT / "reports" / "eda" / "graphs" / "01_data_quality.png",
        ROOT / "reports" / "eda" / "graphs" / "03_hourly_demand.png",
        "Fig. 1. (Left) Raw smart-meter defects resolved by causal cleaning (884 total). (Right) Average 24-hour building demand showing the 400.04 kW evening peak at 20:00 vs. 83.97 kW overnight trough at 02:00.",
    )

    # IV. PROPOSED SOLUTION
    _add_heading(doc, "IV. PROPOSED SOLUTION")
    _add_heading(doc, "A. Causal Data Engineering & Quality Remediation", level=2)
    _add_body(
        doc,
        "Raw 15-minute meter readings (84,670 raw timestamps) and master inventories from GridSmart_Final_Raw_Dataset.xlsx are processed by a causal data engineering pipeline (de_pipeline.py). Duplicate timestamps (10) are deduplicated, missing intervals (12) are reindexed into 84,672 chronological slots, invalid string tokens (108) and negative glitches (120) are coerced and imputed via causal forward-fill (never referencing future timestamps), spike cells (100) are capped, and appliance names (13) are standardized—remediating 884 defects while preserving 5 optional blank emails without fabricating PII. Aggregated hourly tables reconcile exactly (flat_to_building_max_diff_kw = 0.0).",
    )

    _add_heading(doc, "B. Feature Engineering & Exploratory Justification", level=2)
    _add_body(
        doc,
        "Exploratory analysis across 2,939,800 training flat-hour rows confirmed strong predictive signal in historical lags (Lag 168h r = 0.5982, Lag 24h r = 0.5921, Lag 1h r = 0.5629), rolling means (168h r = 0.4577, 24h r = 0.4453), and non-PII flat attributes (House Area vs. flat daily consumption r = 0.9145; Connected Load r = 0.3678). Autocorrelation (ACF) spikes at 24h (0.9633) and 168h (0.9707) justify periodic lag features alongside cyclical time encodings:",
    )
    _add_formula(
        doc,
        "hour_sin = sin(2πh / 24),   hour_cos = cos(2πh / 24),   dow_sin = sin(2πd / 7),   dow_cos = cos(2πd / 7)",
        "1",
    )

    _add_two_figures(
        doc,
        ROOT / "reports" / "eda" / "graphs" / "07_building_flat_heatmap.png",
        ROOT / "reports" / "eda" / "graphs" / "11_flexible_energy.png",
        "Fig. 2. (Left) 20×10 building heatmap of average daily flat consumption (11.09 to 45.81 kWh/day). (Right) Energy split showing 19.52% (872,263 kWh) potentially flexible appliance energy vs. 80.48% fixed/background load.",
    )
    _add_two_figures(
        doc,
        ROOT / "reports" / "eda" / "graphs" / "12_flexible_peak_contribution.png",
        ROOT / "reports" / "eda" / "graphs" / "14_autocorrelation.png",
        "Fig. 3. (Left) Hourly flexible appliance load peaking during daytime/evening hours and averaging only 3.63 kW overnight. (Right) Building demand ACF confirming strong 24h and 168h periodicity.",
    )

    _add_heading(doc, "C. Recursive 24-Hour Machine Learning Demand Forecasting", level=2)
    _add_body(
        doc,
        "Building and shared 200-flat models are trained on a strict 70/15/15 chronological split (14,699 train / 3,151 validation / 3,150 test building hours). Next-day 24-hour evaluation runs recursively: each predicted hour y_hat_t feeds back into lag_1h for hour t+1. Five models—Random Forest, XGBoost, Linear Regression, Seasonal Naive (168h), and Seasonal Naive (24h)—are evaluated using MAE, RMSE, MAPE, WAPE, and R²:",
    )
    _add_formula(
        doc,
        "WAPE = ( Σ |y_t − ŷ_t| / Σ |y_t| ) × 100%,      R² = 1 − Σ(y_t − ŷ_t)² / Σ(y_t − ȳ)²",
        "2",
    )

    _add_heading(doc, "D. Pure Peak-Minimization MILP Optimization (Minimize P_max)", level=2)
    _add_body(
        doc,
        "Given the 24-hour ML demand forecast Total_t and daily flexible appliance requests across all 200 flats, the MILP engine (milp_optimizer.py) uses PuLP and HiGHS over a 36-hour horizon (24h forecast day plus 12h overnight spillover) to minimize building peak demand P_max:",
    )
    _add_formula(doc, "B_t = max(0,  Total_t − OrigFlex_t)      [Fixed Background Separation]", "3")
    _add_formula(doc, "min  P_max + 10⁻⁴ Σ_i (d_i⁺ + d_i⁻)      [Pure Peak Minimization + Stability Tie-Breaker]", "4")
    _add_formula(doc, "Σ_{t ∈ [early_i, late_i)} x_{i,t} = D_i      [Exact Energy & Duration Conservation]", "5")
    _add_formula(doc, "Σ_τ s_{i,τ} = 1,   x_{i,t} = Σ_{τ ≤ t < τ + D_i} s_{i,τ}      [Contiguous Non-Interruptible Cycles]", "6")
    _add_formula(doc, "P_max ≥ B_t + FixedFlex_t + Σ_i P_i · x_{i,t}   ∀ t ∈ {0..23}      [24h Peak Envelope]", "7")
    _add_body(
        doc,
        "Every flat also enforces its sanctioned hourly load limit (fl_flex <= Maximum_Allowed_Load_kW). Operators can optimize all eligible flexible appliances (Default) or target Low (5%), Medium (10%), High (18%), or Custom (%) daily energy shares, filtered by floor or appliance category (Washing Machine, Water Heater, Dishwasher, EV Charger).",
    )

    _add_heading(doc, "E. Automated Resident Notification & Formal Reporting", level=2)
    _add_body(
        doc,
        "Only flats whose schedules change (was_shifted = True) receive minimal-color HTML schedule emails via SMTP (email_service.py) detailing their previous vs. recommended run windows, while pdf_reports.py exports formal PDF Demand Forecast and Flexible Device Schedule reports.",
    )

    # V. ARCHITECTURE DIAGRAM
    _add_heading(doc, "V. ARCHITECTURE DIAGRAM")
    _add_body(
        doc,
        "Fig. 4 illustrates GridSmart's four-layer modular architecture connecting raw data engineering, ML forecasting, MILP optimization, and live FastAPI/React serving.",
    )
    _add_figure(
        doc,
        arch_img,
        "Fig. 4. GridSmart end-to-end 4-layer architecture from causal raw data cleaning to MILP peak shaving and resident notifications.",
        width_in=6.7,
    )

    # VI. EXPERIMENTAL RESULTS
    _add_heading(doc, "VI. EXPERIMENTAL RESULTS")
    _add_heading(doc, "A. Machine Learning Forecasting Performance Evaluation", level=2)
    _add_body(
        doc,
        "Table I summarizes validation performance across 131 recursive 24-hour windows (model_comparison.csv). Random Forest ranked #1 and was selected as the production building model.",
    )
    _add_table(
        doc,
        ["Rank", "Model", "MAE (kW)", "RMSE (kW)", "MAPE (%)", "WAPE (%)", "R²", "Peak Match (%)"],
        [
            ["1", "Random Forest (Selected)", "10.91", "14.93", "6.38", "6.09", "0.9770", "74.81"],
            ["2", "XGBoost Building", "10.92", "14.99", "6.34", "6.10", "0.9768", "75.57"],
            ["3", "Seasonal Naive (168h)", "13.63", "18.72", "7.94", "7.61", "0.9639", "69.47"],
            ["4", "Linear Regression", "14.93", "20.10", "9.14", "8.33", "0.9583", "67.18"],
            ["5", "Seasonal Naive (24h)", "17.11", "26.71", "10.28", "9.55", "0.9264", "66.41"],
        ],
    )
    _add_body(
        doc,
        "On the held-out test set (3,150 hours, evaluation_summary.json), the Random Forest building model achieved MAE = 11.87 kW, RMSE = 16.30 kW, MAPE = 5.64%, WAPE = 5.51%, R² = 0.9772, and 69.47% exact peak-hour match, substantially outperforming the 24-hour seasonal naive baseline (MAE = 18.74 kW, RMSE = 28.13 kW, R² = 0.9322). The shared 200-flat model achieved MAE = 0.27 kW, RMSE = 0.59 kW, and R² = 0.6352, with a 3.65% mean bottom-up reconciliation gap.",
    )

    _add_heading(doc, "B. MILP Peak Demand Optimization Results", level=2)
    _add_body(
        doc,
        "Table II reports the verified MILP optimization output for forecast date 2026-05-15 under Default flexibility (pipelines/04_run_peak_optimization.py).",
    )
    _add_table(
        doc,
        ["Metric", "Value"],
        [
            ["Solver & Status", "PuLP + HiGHS — Optimal"],
            ["Original Forecast Peak Demand", "523.80 kW"],
            ["Optimized Peak Demand", "319.07 kW"],
            ["Absolute & Percentage Peak Reduction", "204.73 kW (39.09%)"],
            ["Appliances Rescheduled", "156 flexible devices"],
            ["Daily Energy Conservation", "100% Conserved (energy_conserved = True)"],
        ],
    )

    _add_heading(doc, "C. Web Application & Resident Interface Validation", level=2)
    _add_body(
        doc,
        "Figures 5–7 present screenshots of the deployed GridSmart web application (FastAPI + React/TypeScript), demonstrating authentication, the 20×10 200-flat Building Overview, 24-hour ML Demand Forecasting, Model Performance diagnostics, and interactive MILP Peak Optimization with resident notifications.",
    )
    _add_two_figures(
        doc,
        ROOT / "reports" / "screenshots" / "after" / "00_login.png",
        ROOT / "reports" / "screenshots" / "after" / "01_building_overview.png",
        "Fig. 5. (Left) GridSmart Login screen with architectural grid backdrop. (Right) Building Overview displaying the 20-floor × 10-flat interactive grid.",
    )
    _add_two_figures(
        doc,
        ROOT / "reports" / "screenshots" / "after" / "03_demand_forecasting.png",
        ROOT / "reports" / "screenshots" / "after" / "04_model_performance.png",
        "Fig. 6. (Left) 24-Hour ML Demand Forecasting with highlighted peak demand. (Right) Model Performance comparison and per-flat accuracy metrics.",
    )
    _add_figure(
        doc,
        ROOT / "reports" / "screenshots" / "after" / "05_peak_optimization.png",
        "Fig. 7. MILP Peak Optimization page showing Before vs. After 24-hour load curves, flexibility share presets, Schedule Change Required device table, PDF export, and SMTP resident notifications.",
        width_in=6.4,
    )

    # VII. CONCLUSION
    _add_heading(doc, "VII. CONCLUSION")
    _add_body(
        doc,
        "This paper presented GridSmart, an integrated ML forecasting and MILP peak optimization framework for multi-unit residential buildings. By pairing causal smart-meter cleaning (884 defects resolved across 84,672 intervals) with recursive Random Forest forecasting (R² = 0.9772, WAPE = 5.51%) and PuLP/HiGHS MILP scheduling, GridSmart reduced building peak demand by 39.09% (from 523.80 kW to 319.07 kW) while conserving 100% of required device energy and protecting essential loads. The full-stack FastAPI/React platform, formal PDF reports, and targeted SMTP notifications make the framework practical for smart-building deployment.",
    )

    # VIII. FUTURE WORK
    _add_heading(doc, "VIII. FUTURE WORK")
    _add_body(
        doc,
        "Future enhancements include connecting live IoT/AMI meter streams via MQTT for real-time telemetry, integrating ambient weather forecasts to refine cooling-load predictions, extending the MILP objective to co-optimize Time-of-Use (ToU) tariffs alongside rooftop solar PV and community battery storage, and enabling automated smart-plug/OCPP actuation with resident mobile confirmation.",
    )

    # IX. REFERENCES
    _add_heading(doc, "IX. REFERENCES")
    refs = [
        "[1] F. Pedregosa et al., \"Scikit-learn: Machine Learning in Python,\" Journal of Machine Learning Research (JMLR), vol. 12, pp. 2825–2830, 2011.",
        "[2] T. Chen and C. Guestrin, \"XGBoost: A Scalable Tree Boosting System,\" Proc. 22nd ACM SIGKDD Int. Conf. on Knowledge Discovery and Data Mining, pp. 785–794, 2016.",
        "[3] S. Mitchell, M. O'Sullivan, and I. Dunning, \"PuLP: A Linear Programming Toolkit for Python,\" University of Auckland, 2011.",
        "[4] Q. Huangfu and J. A. J. Hall, \"Parallelizing the Dual Revised Simplex Method (HiGHS),\" Mathematical Programming Computation, vol. 10, pp. 119–142, 2018.",
        "[5] [Placeholder — IEEE Smart-Meter Data Cleaning & AMI Anomaly Detection Reference]",
        "[6] [Placeholder — IEEE Short-Term Residential Load Forecasting Reference]",
        "[7] [Placeholder — IEEE MILP Home/Building Energy Management Peak Shaving Reference]",
        "[8] [Placeholder — IEEE Multi-Unit Residential EV & Flexible Appliance Coordination Reference]",
    ]
    for ref in refs:
        _add_body(doc, ref, space_after=2.5)

    doc.save(OUT_DOCX)
    print(f"Saved: {OUT_DOCX} ({OUT_DOCX.stat().st_size:,} bytes)")
    return OUT_DOCX


if __name__ == "__main__":
    build_paper()
