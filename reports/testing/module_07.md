# Independent QA Report — Module 07: Forecasting Models & Walk-Forward Evaluation

- **Module Name:** Module 07 — Additional Accuracy and Evaluation Requirements
- **Date:** 2026-12-06
- **Config Used:** `configs/forecasting.yaml` (`horizon_hours=24`, `primary_selection_metric=wape_pct`, `random_seed=42`, `n_jobs=1`)
- **Final Module Status:** **PASS**

---

## 1. Independent QA Checklist Verified

| QA Check | Requirement | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Chronological 70/15/15 split, never random, complete 24h windows | `train`: `18,312` rows (`763` windows, `2012-01-08 00:00:00` to `2014-02-08 23:00:00`); `validation`: `3,912` rows (`163` windows, `2014-02-09 00:00:00` to `2014-07-21 23:00:00`); `test`: `3,912` rows (`163` windows, `2014-07-22 00:00:00` to `2014-12-31 23:00:00`, isolated) | PASS |
| QA-02 | Held-out test dataset isolated from model selection & fitting | `run_forecasting_pipeline` never reads `features_test.parquet` and slices `history_df <= validation_end`; SHA-256 of `data/processed/features_test.parquet` before & after run unchanged (`A2A80AFAC3F5ED020EB7BF373C27F1641986E409345BDE71409A5439974A6EE3`) | PASS |
| QA-03 | Train and compare all 5 required models | `seasonal_naive_24h`, `seasonal_naive_168h`, `linear_regression`, `random_forest`, `xgboost` trained on `features_train.parquet` and saved to `models/module_07/*.joblib` | PASS |
| QA-04 | Complete 24-hour recursive walk-forward validation on identical origins | All 5 models evaluated over the exact same `163` consecutive daily origins (`3,912` hourly validation predictions each) | PASS |
| QA-05 | Zero future actual observation leakage during rollout | `test_walk_forward_24h_zero_future_leakage`: mutating all actuals `>= t0` (`10x + 999`) leaves every predicted value across `t0..t0+23h` bit-for-bit identical (`np.array_equal`) for all 5 models | PASS |
| QA-06 | Regression metrics & explicit undefined-metric handling | `compute_regression_metrics` matches exact hand-calculated MAE, MSE, RMSE, MAPE, WAPE, R²; returns `None` + status strings (`undefined_*_zero_actuals`, `undefined_zero_total_actual`, `undefined_zero_target_variance`) cleanly | PASS |
| QA-07 | Peak magnitude error, peak timing error, hourly & daily breakdown | Verified via `test_peak_magnitude_timing_and_hourly_errors` and persisted to `daily_validation_errors.csv` & `hourly_validation_errors.csv` | PASS |
| QA-08 | Evaluation charts, comparison table, and deterministic training | Verified `model_comparison.csv` sorted ascending by `wape_pct`, 4 PNG figures generated in `reports/forecasting/figures/`, and repeated pipeline execution yields identical metrics (`test_end_to_end_forecasting_pipeline_reproducible_and_isolated`) | PASS |

---

## 2. Observed Walk-Forward Validation Results (163 Origins, 3,912 Hours)

| Rank | Model | MAE (kW) | RMSE (kW) | WAPE (%) | MAPE (%) | R² | Mean Abs Peak Err (kW) | Mean Abs Peak Timing Err (h) | Exact Peak Hour Match (%) | Train Time (s) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `xgboost` | 5,541.226 | 8,620.637 | 2.891 | 2.611 | 0.9857 | 9,820.396 | 1.043 | 48.47% | 1.9760 |
| 2 | `random_forest` | 5,848.005 | 9,365.217 | 3.051 | 2.735 | 0.9832 | 10,564.251 | 1.123 | 44.17% | 32.0058 |
| 3 | `seasonal_naive_24h` | 5,874.695 | 8,945.095 | 3.065 | 2.977 | 0.9846 | 8,438.704 | 1.129 | 44.17% | 0.0000 |
| 4 | `linear_regression` | 7,032.642 | 10,179.968 | 3.669 | 3.652 | 0.9801 | 9,760.851 | 1.687 | 41.72% | 0.0966 |
| 5 | `seasonal_naive_168h` | 12,255.315 | 21,479.715 | 6.394 | 5.343 | 0.9114 | 21,866.826 | 1.264 | 46.63% | 0.0000 |

- **Best Validation Model**: `xgboost` (`2.891%` WAPE, `< 10%` project target, outperforming `seasonal_naive_24h` at `3.065%` WAPE and `seasonal_naive_168h` at `6.394%` WAPE).
- **Peak Demand Note**: While `xgboost` leads overall hourly accuracy (`WAPE`, `MAE`, `RMSE`, `R²`) and peak timing (`1.043` h mean timing error, `48.47%` exact peak hour match), `seasonal_naive_24h` exhibits lower mean absolute peak magnitude error (`8,438.70` kW vs `9,820.40` kW) because autoregressive tree predictions smooth extreme peaks across multi-step recursive rollouts.
- **Note on Deterministic Parallelism**: `n_jobs: 1` is configured in `configs/forecasting.yaml` because multi-threaded `RandomForestRegressor(n_jobs=-1)` tree accumulation order introduced `~1e-14` floating-point non-associativity on near-tied synthetic peak hours. Setting `n_jobs: 1` ensures exact bit-for-bit reproducibility across runs while completing training in ~32 seconds.

---

## 3. Execution Commands & Final Check Summary

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
uv run python scripts/train_forecast_models.py
```

- `uv run ruff check .` -> `All checks passed!`
- `uv run ruff format --check .` -> `87 files already formatted`
- `uv run pytest -m unit -v` -> **`152 passed, 2 deselected in 36.55s`** (`tests/unit/test_forecasting.py`: `7 passed`; 2 live-Docker PostgreSQL integration tests deselected under `-m unit` because Docker Desktop service is stopped in this environment)
- `uv run python scripts/train_forecast_models.py` -> exit code `0`, generated all 5 `.joblib` models + `training_metadata.json` in `models/module_07/` and all CSV, JSON, Markdown, and 4 PNG figure outputs in `reports/forecasting/`
