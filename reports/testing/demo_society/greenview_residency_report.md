# GreenView Residency — 200-Flat Smart Residential Society Simulation & Verification Report

**Environment B:** `data/demo_society/` | `models/demo_society/` | `reports/demo_society/` | `reports/testing/demo_society/`  
**Environment A (Preserved Intact):** `data/raw_excel/` | `models/module_08/` | `reports/`

> **Mandatory Data Provenance & Disclaimer:** All GreenView Residency master profiles, non-dialable phone placeholders (`DEMO-0001`–`DEMO-0200`), `@example.com` emails, smart-meter readings, appliance sessions, weather, occupancy, and simulated Time-of-Use tariffs are **synthetic demonstration data**. They do not represent actual residents, real smart meters, or verified real-world forecasting accuracy.

---

## 1. Raw Excel Datasets Generated (`2024-01-01` – `2026-05-31`)

- **Master & Tariff Workbooks (`9` `.xlsx` files):**
  - `data/demo_society/raw/master_data/raw_society.xlsx` (`1` row: `SOC_GREENVIEW_01`, `GreenView Residency`, `4` buildings, `200` flats, `480.0 kW` grid capacity)
  - `data/demo_society/raw/master_data/raw_buildings.xlsx` (`4` rows: Buildings `A`, `B`, `C`, `D`, `10` floors, `50` flats each, `130.0 kW` building capacity)
  - `data/demo_society/raw/master_data/raw_flats.xlsx` (`200` unique flats: `A-101`..`D-1005`, `1 BHK`/`2 BHK`/`3 BHK`)
  - `data/demo_society/raw/master_data/raw_residents.xlsx` (`200` fictional residents, non-dialable `DEMO-xxxx` phones, `@example.com` emails)
  - `data/demo_society/raw/master_data/raw_smart_meters.xlsx` (`204` meters: `200` residential + `4` `common_area_meter`)
  - `data/demo_society/raw/master_data/raw_appliances.xlsx` (`2,217` appliances across `14` household categories)
  - `data/demo_society/raw/tariffs/raw_electricity_tariffs.xlsx` (`4` simulated ToU bands in INR/kWh)
  - `data/demo_society/raw/master_data/raw_weather.xlsx` & `raw_occupancy.xlsx` (`21,168` hourly rows)
- **Monthly Operation & Meter Reading Workbooks:**
  - `29` monthly appliance operation workbooks (`raw_device_operation_2024_01.xlsx`..`2026_05.xlsx`): `249,297` sessions
  - `29` monthly 15-min meter reading workbooks (`raw_meter_readings_2024_01.xlsx`..`2026_05.xlsx`): `17,273,146` rows (`< 1,048,576` rows per sheet) with `188` documented synthetic defect batches logged privately in `data/demo_society/metadata/private_anomaly_manifest.json`
  - `data/demo_society/raw/device_schedules/raw_flexible_device_requests.xlsx` (including overnight EV charging requests crossing midnight)
- **Dataset Index & Archive:**
  - [GridSmart_Demo_Dataset_Index.xlsx](file:///d:/third-year-sem1-edi/data/demo_society/metadata/GridSmart_Demo_Dataset_Index.xlsx)
  - `data/demo_society/raw/GridSmart_Demo_Raw_Excel_2024_2026.zip` (`1,139.3 MB`)

---

## 2. Data Engineering, DB Load & Reconciliation

- **Cleaned Meter Rows:** `17,272,972` accepted rows (deduplicated, causally imputed, standardized)
- **Hourly Aggregations:** `21,168` society hours, `84,672` building hours, `4,233,600` flat hours
- **Flat → Building → Society Reconciliation Max Diff:** `0.000000 kW`
- **Database Schema (`demo_society`):** Loaded `1` society, `4` buildings, `200` flats, `200` residents, `2,217` appliances, `21,168` society hours, `84,672` building hours into `.tmp/demo_society.sqlite`

---

## 3. ML Forecasting Evaluation (Synthetic Demonstration Data)

- **Society Model (`xgboost_society`, 70:15:15 chronological split, zero PII features):**
  - Held-out Test **WAPE:** `3.8710%` | **R²:** `0.9854`
- **Building-Level Held-Out Test WAPE:**
  - `BLD_A`: `6.015%` | `BLD_B`: `6.115%` | `BLD_C`: `5.867%` | `BLD_D`: `5.845%`
- **Shared Flat-Level Model Test WAPE:** `24.992%`

---

## 4. Coordinated 200-Flat MILP & ToU Cost Optimization (`2026-05-15`, `balanced`)

- **Solver Status:** `optimal` (`is_valid = True`, `0` constraint violations)
- **Peak Shaving:** `459.0 kW` → `291.93 kW` (**`36.4%` reduction**)
- **ToU Energy Charges:** `INR 45,827.54` → `INR 38,878.28` (**`INR 6,949.26` saved**)
- **Devices Rescheduled:** `370` appliances across opted-in flats (`0` opted-out devices moved)

---

## 5. Automated Verification Results

- **Python `pytest -m "unit or e2e" -q`:** **207 passed** (including `tests/unit/test_demo_society.py` exhaustive brute-force MILP optimality, consent, overnight EV, infeasible capacity, and live FastAPI `/api/v1/society/*` endpoints)
- **Frontend `tsc --noEmit && vite build`:** **passed**
- **Frontend Vitest (`npm test`):** **3 test files / 14 tests passed**
- **Playwright Real-Backend Browser E2E (`npm run test:e2e`):** **4 passed** (`desktop-edge` & `mobile-edge` across both GreenView Residency 6-tab and UCI 4-tab environments, zero console/page/HTTP errors)
- **Limitations:** Local PostgreSQL `integration` tests (`pytest -m integration`) remain blocked on this host because Docker Desktop is stopped (`FATAL: role "gridsmart" does not exist`); the live backend persists Environment A and Environment B via SQLite.
