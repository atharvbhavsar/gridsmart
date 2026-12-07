# GridSmart — Final 200-Flat Building Energy Management System Verification Report

> **Synthetic Data & Demonstration Disclaimer:** All flat characteristics, house areas, fictional resident details (`DEMO-0001`–`DEMO-0200`, `@example.com`), smart-meter measurements, appliance histories, and model evaluation metrics for GreenView Residency are synthetically generated for academic and technical demonstration. They do not represent real-world physical meters or live electricity billing. Real SMTP email sending is strictly gated to an allowlist of approved demonstration recipients and requires configured sender environment credentials (`.env.example`).

---

## 1. Combined Raw Excel Workbook

- **File Location:** `data/final_building/raw/GridSmart_Final_Raw_Dataset.xlsx` (the ONLY primary raw `.xlsx` workbook inside `data/final_building/raw/`)
- **File Size:** `102.36 MB` (`SHA-256: fb3309ea323c299411329ad895c281b60eb6273e40f7ef0ff590ba4e4f3003c2`)
- **Date Range:** `2024-01-01 00:00:00` to `2026-05-31 23:45:00` (`15-minute` cadence)
- **Worksheets (`8`):**
  1. `Flat_Master` (`200` rows × `25` cols — single building `GreenView Residency`, `20` floors, `10` flats/floor: `101`–`2010`, `1 BHK`/`2 BHK`/`3 BHK`/`4 BHK`, house/carpet area in sq.ft., non-dialable fictional contacts)
  2. `Appliance_Master` (`2,295` rows × `20` cols — realistic per-flat appliance portfolios)
  3. `Raw_Meter_Readings_kW` (`84,670` wide rows × `201` cols: `Timestamp` + `Flat_101_kW`..`Flat_2010_kW`)
  4. `Meter_Electrical_Metadata` (`84,660` rows × `10` cols — building power kW, interval energy kWh, voltage V, current A, power factor, status)
  5. `Appliance_Consumption` (`247,460` rows × `16` cols — sparse operating-session logs)
  6. `Flexible_Device_Requests` (`1,563` rows × `16` cols — including overnight EV charging requests crossing midnight)
  7. `Data_Dictionary` (`9` rows × `8` cols)
  8. `Dataset_Information` (`13` rows × `2` cols)
- **Private QA Defect Manifest (outside `raw/`):** `data/final_building/metadata/private_anomaly_manifest.json` (`318` injected synthetic defect entries)

---

## 2. Data Engineering & Database Load Statistics

- **Raw → Cleaned Pipeline (`src/gridsmart/final_building/de_pipeline.py`):**
  - Master Cleaning: `200` flats, `2,295` appliances, `13` appliance spelling inconsistencies standardized, `5` missing optional dummy emails logged, FK checks passed (`100%` match)
  - Smart-Meter Cleaning: `84,670` raw 15-min timestamps → `84,672` cleaned 15-min timestamps (`10` duplicate timestamps resolved, `12` dropped intervals recovered causally, `22` invalid string cells, `40` negative cells, `205` missing cells imputed, `35` spike cells capped)
  - Hourly Aggregation: `4,233,600` hourly flat rows + `21,168` hourly building rows
  - Building Mean / Peak Demand: `211.1 kW` mean / `546.9 kW` peak
  - **Flat → Building Reconciliation Max Difference:** `0.000000 kW`
- **Database Schema (`final_building` in `.tmp/final_building.sqlite`):**
  - Loaded `200` flats, `2,295` appliances, `21,168` building hourly records (zero cost/tariff tables in active schema)

---

## 3. Forecasting Model Performance (`70:15:15` Chronological Split, Zero PII Features)

- **Selected Building Model:** `xgboost_building` (trained in `44.07 s` across `14,699` train / `3,151` validation / `3,150` test hours)
- **Building Held-Out Test (`2026-01-20 18:00` – `2026-05-31 23:00`, `131` windows):**
  - **XGBoost (`xgboost_building`):** `MAE = 7.63 kW`, `RMSE = 11.20 kW`, `WAPE = 3.5439%`, `MAPE = 3.5812%`, `R² = 0.9892`, Mean Abs Peak Magnitude Error = `11.59 kW`, Exact Peak Hour Match = `67.94%`
  - **Baseline (`seasonal_naive_24h`):** `MAE = 18.74 kW`, `RMSE = 28.13 kW`, `WAPE = 8.6992%`, `R² = 0.9322`
- **Shared Global 200-Flat Model (`models/final_building/flat_shared_model.joblib`, using House Area, Occupants, Connected Load, Sanctioned Load, Flat Type, Lags & Calendar):**
  - Aggregate Held-Out Test (`200` individually evaluated flats in `reports/final_building/per_flat_evaluation.parquet`): `MAE = 0.2717 kW`, `RMSE = 0.5943 kW`, `WAPE = 25.2178%`, `R² = 0.6352`
  - Bottom-up 200-flat sum reconciliation mean gap vs direct building model: `3.03%`

---

## 4. MILP Peak Minimization (`Minimize P_max`, Zero Cost Objectives)

- **Test Date (`2026-05-15`, HiGHS solver):**
  - **Solver Status:** `optimal` (`is_valid = True`, `0` constraint violations)
  - **Original Building Peak:** `495.0 kW`
  - **Optimized Building Peak:** `322.01 kW`
  - **Peak Reduction:** `172.99 kW` (**`34.95%`**)
  - **Energy Conservation:** `total_energy_before_kwh == total_energy_after_kwh` (`energy_conserved = True`)
  - **Scheduling Summary:** `159` participating flats, `160` appliances rescheduled (`0` cost/currency terms anywhere)

---

## 5. Email Integration & Cost-Removal Verification

- **Strict Approved Allowlist:** `atharvbhavsar99@gmail.com`, `aq593715@gmail.com`, `bhavsaratharv9@gmail.com` (`DEMO_ALLOWED_RECIPIENTS` env config + HTTP `403` rejection of unauthorized/dummy `@example.com` recipients).
- **Verified Behaviors (`tests/unit/test_final_building.py::test_final_email_allowlist_and_mocked_smtp`):**
  - Missing `SMTP_USERNAME`/`SMTP_APP_PASSWORD` explicitly reports `failed_missing_credentials` (never fabricates delivery).
  - Mocked `smtplib.SMTP` submission verifies TLS + authentication + email dispatch (`submitted_to_smtp`) + duplicate-send prevention (`duplicate_prevented`) + JSON delivery audit log.
  - `.env.example` provides credential placeholders only; no real SMTP secrets are stored in code or Git.

---

## 6. Automated Test Results

- **`uv run ruff check .` & `uv run ruff format --check .`:** Passed (`0` errors across `220` files)
- **`uv run pytest -m "unit or e2e" -q`:** **211 passed** (exit code `0` — covers UCI regression suite, society suite, and `tests/unit/test_final_building.py`)
- **`frontend` (`npm run typecheck`, `npm test`, `npm run build`):** Passed (`tsc --noEmit`, `3` Vitest files / `14` tests, `vite build`)
- **`frontend` Playwright Real-Backend E2E (`npm run test:e2e`):** **4 passed (`19.3s`)** (`[desktop-edge]` and `[mobile-edge]` across the 5-page GreenView Residency workflow including `200`-flat grid, Flat `305` profile drawer, Actual vs Predicted chart, Per-flat Model Performance, MILP + Animated Mini Grid + 24h Simulator + Approved Email controls + strict Cost-Removal DOM assertion, plus UCI regression flow)
- **Blocked / Host Limitations:**
  - Live PostgreSQL `pytest -m integration` remains blocked on this Windows host because Docker Desktop is stopped (`FATAL: role "gridsmart" does not exist`); the live backend persists via SQLite WAL while `src/gridsmart/final_building/db_models.py` targets PostgreSQL `final_building` schema natively.
  - Live SMTP inbox delivery depends on setting real `SMTP_USERNAME` & `SMTP_APP_PASSWORD` credentials in runtime environment variables (unconfigured by design for credential security).

---

## 7. Key Files Created / Modified

- **Config & Env:** `configs/final_building.yaml`, `.env.example`
- **Backend Core (`src/gridsmart/final_building/`):** `config.py`, `excel_builder.py`, `de_pipeline.py`, `db_models.py`, `ml_pipeline.py`, `milp_optimizer.py`, `email_service.py`, `service.py`
- **Scripts & API:** `scripts/build_final_raw_excel.py`, `scripts/run_final_building_pipeline.py`, `backend/routers/final_building.py`, `backend/app.py`
- **Frontend (`frontend/src/`):** `api/finalClient.ts`, `components/final/FlatProfilePanel.tsx`, `pages/final/BuildingOverviewPage.tsx`, `pages/final/FinalFlatManagementPage.tsx`, `pages/final/FinalForecastingPage.tsx`, `pages/final/FinalPerformancePage.tsx`, `pages/final/FinalOptimizationPage.tsx`, `components/layout/AppLayout.tsx`, `App.tsx`
- **Tests & Reports:** `tests/unit/test_final_building.py`, `frontend/e2e/gridsmart.spec.ts`, `reports/final_building/*`, `reports/testing/final_building_verification.md`
