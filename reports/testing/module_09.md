# Independent QA Report — Module 09: 24-Hour Forecasting Engine

- **Module Name:** Module 09 — 24-Hour Forecasting Engine
- **Date:** 2026-12-06
- **Config Used:** `configs/engine.yaml`
- **Approved Model Loaded:** `models/module_08/final_model.joblib` (`xgb_lr05_d4_n400_sub85_l1`, `xgboost`, `recursive` strategy)
- **Final Module Status:** **PASS**

---

## 1. Independent QA Checklist Verified

| QA Check | Requirement | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Load only approved Module 08 model artifact & metadata | `ForecastingEngine.from_settings` reads `final_model.joblib`, `frozen_selection.json`, `feature_schema.json`, and `configs/features.yaml`; records `model_version`, `model_family`, `forecast_strategy`, `feature_version`, and `dataset_id` | PASS |
| QA-02 | Chronological & lookback input validation | Rejects missing/insufficient history (`< 168h`), missing/gapped hourly timestamps in `[origin-168h .. origin-1h]`, NaT, duplicates, and negative/non-finite historical demand (`test_engine_validation_insufficient_history_and_guardrails`) | PASS |
| QA-03 | Zero future actual observation leakage | Filters strictly `timestamp_start < forecast_origin`; mutating all future rows `>= origin` (`9x + 500`) leaves all 24 predictions & `run_id` bit-for-bit identical | PASS |
| QA-04 | Exact offline evaluation parity (recursive & direct) | `test_engine_matches_module_08_real_artifacts` reproduces real Module 08 held-out test origins (`2014-07-22`, `2014-10-15`, `2014-12-31`) within `< 1e-9` of `reports/tuning/test_predictions.csv`; synthetic recursive & direct parity tests within `1e-12` | PASS |
| QA-05 | Exactly 24 chronological hourly predictions & valid guardrails | Rejects `NaN`/`inf` and physically negative (`< 0.0` kW) or excessive (`> max_valid_kw`) predictions under `"raise"` policy; clamps cleanly under `"clip_lower_zero"` policy; omits uncalibrated uncertainty bounds cleanly (`lower_bound_kw=null`, `upper_bound_kw=null`) | PASS |
| QA-06 | Consistent repeated results | Deterministic `uuid5` `run_id` + deterministic single-threaded predictions produce identical responses across repeated calls | PASS |
| QA-07 | Database schema migration & idempotent persistence | Alembic migration `20261206_0002_forecast_tables.py` compiles cleanly (`CREATE TABLE gridsmart.forecast_runs` & `forecast_points`); SQLite transaction/FK/idempotent upsert/round-trip `fetch_forecast_run` verified (`1` run, `24` points) | PASS |
| QA-08 | CLI runner & historical replay examples | `scripts/run_forecast.py` generated `example_forecast_2014_07_22.json` and `example_forecast_2014_12_25.json` (`execution_mode="historical_replay"`); missing `--config` exits `1` | PASS |

---

## 2. Execution Commands & Verification Summary

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
uv run python scripts/run_forecast.py --origin "2014-07-22 00:00:00" --output-json reports/forecast_engine/example_forecast_2014_07_22.json
uv run python scripts/run_forecast.py --origin "2014-12-25 00:00:00" --output-json reports/forecast_engine/example_forecast_2014_12_25.json
```

- `uv run ruff check .` -> `All checks passed!`
- `uv run ruff format --check .` -> `105 files already formatted`
- `uv run pytest -m unit -v` -> **`164 passed, 2 deselected in 45.17s`** (including all 7 tests in `tests/unit/test_forecast_engine.py`; 2 live-Docker PostgreSQL integration tests deselected under `-m unit` because Docker is stopped in this environment)
- Historical replay CLI examples -> both exited cleanly with `0`, producing `example_forecast_2014_07_22.json` (`6,008,940.52 kWh`) and `example_forecast_2014_12_25.json` (`4,149,691.80 kWh`).
