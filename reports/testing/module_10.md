# Independent QA Report — Module 10: Peak Demand Detection & Risk Analysis

- **Module Name:** Module 10 — Peak Demand Detection
- **Date:** 2026-12-06
- **Config Used:** `configs/peak_risk.yaml` (`configured_capacity_kw=360000.0`, `is_simulated_capacity=true`, thresholds `75% / 90% / 100%`)
- **Final Module Status:** **PASS**

---

## 1. Independent QA Checklist Verified

| QA Check | Requirement | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Maximum predicted demand & all tied peak timestamps | Exact float & tie tolerance handling verified in `test_peak_ties_multiple_periods_exceedances_and_load_factor` (`[19, 20]` tied at `110.0 kW`) + `TIED_PEAK_TIMESTAMPS` warning | PASS |
| QA-02 | Minimum, average, total energy, and load factor (`avg / peak`) | Exact arithmetic verified across 24h series plus explicit `undefined_zero_peak_demand` guard when `peak_kw == 0` | PASS |
| QA-03 | Configurable Normal / High / Critical / Overload thresholds | `classify_utilization` verified at exact boundaries (`74.999%`->`normal`, `75.0%`->`high`, `89.999%`->`high`, `90.0%`->`critical`, `100.0%`->`critical`, `100.001%`->`overload`) and strict ordering validator | PASS |
| QA-04 | Consecutive high-risk grouping & capacity exceedances | Contiguous 1-hour run detection splits multiple separated peak windows (`3h` + `4h`) and quantifies exceedance duration (`2h`), `max_excess_kw`, and `total_excess_kwh` | PASS |
| QA-05 | Honest handling of unknown & simulated capacity | When `configured_capacity_kw=None`, utilization & overload risks are omitted (`unknown_capacity`, `CAPACITY_UNKNOWN`); when simulated capacity is configured, `is_simulated_capacity=true` & explicit disclaimers/prefixes prevent claiming actual physical grid overload | PASS |
| QA-06 | Traceability, DB persistence & Alembic migration | Linked via `run_id` FK to `gridsmart.forecast_runs` & `dataset_id` FK to `gridsmart.datasets`; Alembic `0003` compiles cleanly; SQLite FK check + idempotent double-upsert & `fetch_peak_analysis` verified | PASS |

---

## 2. Observed Real-Forecast Replay Analysis (Simulated 360,000 kW Reference)

| Replay Date | Run ID | Peak (kW) & Hour | Min (kW) | Avg (kW) | Load Factor | Max Util (%) | Risk Level | Peak Periods | Exceedances |
|---|---|---:|---:|---:|---:|---:|---|---:|---:|
| `2014-07-22` | `8e8af853-7fc9-566d-b151-9f2c5ed2d5f1` | `365,774.41` (step `17`, `16:00`) | `109,642.44` | `250,372.52` | `0.6845` | `101.60%` | `overload` (simulated) | `1` (`12h`: `10:00`–`21:00`) | `1` (`4h`: `15:00`–`18:00`, `+13,953.63 kWh` excess) |
| `2014-12-25` | `4475124a-1978-5610-ac0a-a1da4e20458c` | `227,244.39` (step `18`, `17:00`) | `95,093.48` | `172,903.82` | `0.7609` | `63.12%` | `normal` | `0` | `0` |

> [!NOTE]
> The `360,000.0 kW` reference capacity and `75% / 90% / 100%` tiers are **simulated demonstration thresholds** only (`is_simulated_capacity=true`); they do not represent real feeder/transformer limits or actual physical grid overload risk.

---

## 3. Execution Commands & Verification Summary

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
uv run python scripts/detect_peaks.py --forecast-json reports/forecast_engine/example_forecast_2014_07_22.json
uv run python scripts/detect_peaks.py --forecast-json reports/forecast_engine/example_forecast_2014_12_25.json
```

- `uv run ruff check .` -> `All checks passed!`
- `uv run ruff format --check .` -> `114 files already formatted`
- `uv run pytest -m unit -v` -> **`170 passed, 2 deselected in 47.24s`** (all 6 tests in `tests/unit/test_peak_detection.py` passed; 2 live-Docker PostgreSQL integration tests deselected under `-m unit` because Docker is stopped in this environment)
- CLI peak analysis reports persisted in `reports/peak_detection/peak_analysis_2014_07_22.json` and `reports/peak_detection/peak_analysis_2014_12_25.json`.
