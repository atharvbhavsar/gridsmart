# GridSmart — Raw Excel Dataset Extension & Complete Pipeline Rebuild Report

**Dataset ID:** `uci_eld_2012_2026_extended_v1`  
**Provenance Boundary:** `2011-01-01 00:15:00` – `2015-01-01 00:00:00` (`real_historical`) | `2015-01-01 00:15:00` – `2026-05-31 23:45:00` (`synthetic_generated`)

---

## 1. Original Dataset Inspection (`LD2011_2014.txt`)

- **Source File:** `data/raw/LD2011_2014.txt` (semicolon-delimited `;`, comma decimal separator `,`, double-quoted, UTF-8)
- **Dimensions:** `140,256` rows × `370` customers (`MT_001` – `MT_370`), `15-min` cadence
- **Coverage:** `2011-01-01 00:15:00` to `2015-01-01 00:00:00` (`0` duplicate timestamps)
- **Raw Characteristics:** `20.15%` zero cells (pre-onboarding meters and DST spring-forward intervals), community mean `195,556.94 kW`, community max `452,652.60 kW`, active cross-customer correlation mean `0.7205` / median `0.7953`
- **Audit Report:** [original_txt_analysis.md](file:///d:/third-year-sem1-edi/reports/data_audit/original_txt_analysis.md)

---

## 2. Raw Excel Dataset Generation (2011 – May 2026)

- **Directory:** `data/raw_excel/` (`16` yearly raw `.xlsx` workbooks + `GridSmart_Dataset_Index.xlsx` + `GridSmart_Raw_Excel_2011_2026.zip` at `1,535.18 MB`)
- **Total Ingested Raw Rows:** `540,468` rows × `370` customers
- **Data Provenance:**
  - `GridSmart_Raw_2011.xlsx` (`35,039` rows) through `GridSmart_Raw_2014.xlsx` (`35,040` rows): exact `real_historical` measurements matching `LD2011_2014.txt`
  - `GridSmart_Raw_2015.xlsx` (`35,040` rows): mixed boundary (`2015-01-01 00:00:00` `real_historical`, remaining `synthetic_generated`)
  - `GridSmart_Raw_2016.xlsx` through `GridSmart_Raw_2025.xlsx` + `GridSmart_Raw_2026_Jan_May.xlsx` (`14,495` rows): `synthetic_generated`
- **Controlled Raw-Data Quality Issues Injected (Synthetic Only):** `876` documented anomalies (missing readings, negative values, invalid numeric strings `ERR_METER`/`N/A`, isolated sensor spikes, slash timestamp variants, dropped intervals, exact/conflicting duplicates, unordered swaps) logged in [synthetic_anomaly_manifest.json](file:///d:/third-year-sem1-edi/reports/data_audit/synthetic_anomaly_manifest.json)

---

## 3. Synthetic Data Statistical Validation

- **Real (`2013–2014`):** mean `223,572.40 kW`, 15-min lag-1 autocorr `0.9932`, 24h lag-96 autocorr `0.9843`, cross-customer corr mean `0.4578`
- **Synthetic (`2015–May 2026`):** mean `239,835.54 kW`, 15-min lag-1 autocorr `0.9925`, 24h lag-96 autocorr `0.8913`, cross-customer corr mean `0.4608`
- **Validation Report & Plot:** [synthetic_validation_report.md](file:///d:/third-year-sem1-edi/reports/data_audit/synthetic_validation_report.md) and [real_vs_synthetic_comparison.png](file:///d:/third-year-sem1-edi/reports/data_audit/figures/real_vs_synthetic_comparison.png)

---

## 4. Data Engineering Pipeline Rebuild

- **Excel Ingestion (`calamine` + SHA-256 duplicate guard):** `540,468` rows loaded into `data/interim/raw_excel_ingested.parquet` with manifest `data/raw_excel/ingestion_manifest.json`
- **Profiling (`profile_dataset`):** `311` active customers selected
- **Causal Cleaning (`clean_dataset`):** `505,439` accepted rows (`25,204` corrected cells, `3,704` flagged spikes, `0` quarantined rows)
- **Hourly Transformation (`transform_dataset`):** `126,360` hourly rows covering `2012-01-01 00:00:00` to `2026-05-31 23:00:00` (`energy_diff_kwh = 0.0`)

---

## 5. Feature Engineering, Model Retraining & Evaluation

- **70:15:15 Chronological Split (`27` features):** `88,320` train / `18,936` validation / `18,936` test rows
- **Selected Production Model:** `xgboost_direct_24h` (`n_estimators=350`, `learning_rate=0.05`, `max_depth=8`, `subsample=0.8`, `colsample_bytree=0.85`, `reg_lambda=5.0`, `reg_alpha=1.0`; `best_val_round=343`, `best_val_rmse_kw=7809.1896`)
- **Synthetic-Extended Evaluation (`2024-04-03` – `2026-05-31`):**
  - **Validation:** `WAPE = 9.4347%`, `RMSE = 31,787.32 kW`, `R² = 0.8781`
  - **Held-Out Test (`789` windows / `18,936` rows):** `WAPE = 8.9983%`, `RMSE = 30,343.15 kW`, `MAE = 20,087.47 kW`, `R² = 0.8844` (vs `seasonal_naive_24h`: `WAPE = 11.4862%`, `RMSE = 39,630.78 kW`, `R² = 0.8028`)
- **Separate Real-Data Benchmark (`2012–2014` real observations only, [real_data_benchmark.json](file:///d:/third-year-sem1-edi/reports/tuning/real_data_benchmark.json)):**
  - `train_rows = 18,312`, `test_rows = 3,912` (`2014-07-22 00:00:00` – `2014-12-31 23:00:00`)
  - `WAPE = 1.8762%`, `RMSE = 6,154.08 kW`, `MAE = 3,937.83 kW`, `R² = 0.9946`

---

## 6. Post-Dataset Future Forecast & MILP Integration (`2026-06-01`)

- **June 1, 2026 (`2026-06-01T00:00:00`, `scheduled_forecast`):**
  - Forecast peak: `348,133.1 kW` | Daily energy: `5,793,632.8 kWh` (`24` horizons)
  - MILP Optimization (`medium` scenario): `status = optimal`, `363,835.6 kW -> 348,133.1 kW` (`4.32%` reduction), `is_valid_schedule = True`, `flexible_energy_preserved = True`
