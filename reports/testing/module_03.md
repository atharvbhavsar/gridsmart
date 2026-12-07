# Independent QA Report — Module 03: Data Profiling and Exploratory Data Analysis

- **Module Name:** Module 03 — Data Profiling and Exploratory Data Analysis
- **Date:** 2026-12-06
- **Raw Dataset Verified:** `data/raw/LD2011_2014.txt` (SHA-256 `d51565f2cb5a6b768d06ba1bbd3c084c6e2f3aab07f00c6f2dcb80e90175124b`, confirmed unmodified)
- **Final Module Status:** **PASS**

---

## 1. Independent QA Checklist Verified

| QA Check | Requirement | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Missing-value counts & denominator | Verified controlled fixture (`1` NaN / `10` cells = `10.0%`, `completeness_pct = 80.0%`) in `test_profiling_qa.py` and real data (`0` NaNs / `51,894,720` cells = `0.0%`) | PASS |
| QA-02 | Duplicate detection | Verified `duplicate_timestamp_count == 1` on controlled duplicate-timestamp fixture and `0` on `LD2011_2014.txt` | PASS |
| QA-03 | Zero-reading counts & denominator | Verified controlled fixture (`2` zeros / `10` cells = `20.0%`, `C1` `1/5 = 20.0%`) and real data (`10,457,342 / 51,894,720 = 20.1511%`) | PASS |
| QA-04 | Invalid-value detection | Verified controlled fixture (`1` finite negative `-5.0`, `1` `-inf`, `1` `NaN`) — caught & fixed `-inf` double-counting bug in `negative_reading_count` | PASS |
| QA-05 | Timestamp-gap calculations & sampling frequency | Verified missing `00:30:00` detected (`missing_timestamp_count == 1`) and `observed_step_minutes_counts == {'0.0': 1, '15.0': 2, '30.0': 1}`; real data has `0` gaps (`140,255` steps of `15.0` min) | PASS |
| QA-06 | Mean, median, and standard deviation | Verified hand-calculated cell & per-customer mean, median, and sample `std` (`ddof=1`) in `test_profiling_qa.py` and independent stdlib recalculation on real data | PASS |
| QA-07 | Customer completeness & active-span rules | Verified `completeness_pct` (`(n_rows - missing) / n_rows * 100`) and `active_zero_pct` (`active_zeros / active_span * 100`) plus all 8 rejection rules independently | PASS |
| QA-08 | Daylight-saving-time anomaly detection | Verified March spring-forward & October fall-back detection including missing `01:00:00` / unsorted timestamps (`test_profiling_qa.py`), and quantified 2011–2014 DST behavior on real data | PASS |
| QA-09 | Graph labels & measurement units | Verified dynamic client count title, explicit axis labels, and consistent `MW` (`/ 1000.0`), `%`, `Count`, and `kW / Customer Mean` units across all 7 figures | PASS |
| QA-10 | Independent recalculation from raw records | Recomputed stats directly via Python stdlib `csv` + `statistics` for `MT_001`, `MT_100`, `MT_223`, `MT_370`; matched `customer_profile.csv` within `<1e-5` | PASS |
| QA-11 | Raw data immutability | Verified `LD2011_2014.txt` SHA-256 unchanged (`d51565f2cb5a6b768d06ba1bbd3c084c6e2f3aab07f00c6f2dcb80e90175124b`) | PASS |

---

## 2. Independent Recalculation vs `customer_profile.csv` (Real Raw Data)

Computed directly from `data/raw/LD2011_2014.txt` using Python stdlib `csv` and `statistics` (zero shared code with `gridsmart.profiling`):

| Customer | Mean (kW) | Median (kW) | Sample Std (kW) | Active Zero % | Selection Status |
| :--- | ---: | ---: | ---: | ---: | :--- |
| `MT_001` | `3.9708` | `1.2690` | `5.9840` | `5.4203%` | Excluded (`active_zero_fraction_exceeded`) |
| `MT_100` | `44.1621` | `19.3076` | `50.4250` | `0.0038%` | Selected |
| `MT_223` | `336.2102` | `0.0000` | `412.8705` | `0.0066%` | Excluded (`inactive_before_end_cutoff`) |
| `MT_370` | `8722.3551` | `0.0000` | `9195.1558` | `0.2183%` | Excluded (`first_nonzero_after_cutoff`) |

All values matched `reports/profiling/customer_profile.csv` within `<1e-5`, and `overview.zero_reading_pct = 20.1511%` matched `10,457,342 / (140,256 * 370) * 100`.

---

## 3. Defects Identified & Fixes Applied During QA

| Defect ID | Severity | Description | Fix Applied | Verification After Fix |
| :--- | :--- | :--- | :--- | :--- |
| QA-M03-01 | Medium | `compute_dataset_overview` and `compute_customer_profiles` used `(arr < 0.0).sum()`, which double-counted `-np.inf` as both an infinite value and a negative reading (`2` instead of `1` in controlled QA fixture). | Updated both functions in `src/gridsmart/profiling/analyzer.py` to `(np.isfinite(arr) & (arr < 0.0)).sum()`. | `test_exact_hand_calculated_statistics_and_denominators` passed (`negative_reading_count == 1`, `infinite_value_count == 1`). |
| QA-M03-02 | Low | `analyze_dst_anomalies` used `.loc[start:end]` assuming sorted timestamps and presence of `01:00:00`. | Replaced with boolean range masks `(index >= start) & (index <= end)` in `src/gridsmart/profiling/analyzer.py`. | `test_dst_anomaly_handles_missing_0100_and_unsorted_index` passed. |
| QA-M03-03 | Low | `_plot_historical_demand` hardcoded `"All 370 Clients"` in the figure title, and subplots in `06_unusual_readings_boxplots.png` / `07_seasonal_consumption_patterns.png` lacked explicit X-axis labels. | Made client count dynamic (`{bundle.overview.customer_count} Clients`) and added explicit X-axis labels (`Customer ID`, `Time Window`, `Month`) in `src/gridsmart/profiling/visualizations.py`. | `test_chart_titles_labels_and_units_match_data` passed; regenerated all 7 figures cleanly. |

---

## 4. Test Execution Commands & Observed Results

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
uv run python scripts/profile_dataset.py
```

- `uv run ruff check .` → `All checks passed!`
- `uv run ruff format --check .` → `46 files already formatted`
- `uv run pytest -m unit -v` → `113 passed, 1 deselected in 24.94s` (0 warnings)
- `uv run python scripts/profile_dataset.py` → Exit code `0`, `140,256` rows, `370` customers, `311` selected, `7` PNGs regenerated
- Independent raw recalculation & SHA-256 verification → Exact match; `LD2011_2014.txt` SHA-256 unchanged (`d51565f2cb5a6b768d06ba1bbd3c084c6e2f3aab07f00c6f2dcb80e90175124b`).
