# Independent QA Report — Module 08: Model Tuning & Held-Out Test Evaluation

- **Module Name:** Module 08 — Model Tuning and Evaluation
- **Date:** 2026-12-06
- **Config Used:** `configs/tuning.yaml` (`horizon_hours=24`, `primary_selection_metric=wape_pct`, `random_seed=42`, `n_jobs=1`, `retrain_on_train_val=true`, `evaluate_direct_comparison=true`)
- **Final Module Status:** **PASS**

---

## 1. Independent QA Checklist Verified

| QA Check | Requirement | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Controlled hyperparameter tuning using train & validation periods ONLY | 17 trials (10 XGBoost configs sweeping `learning_rate`, `max_depth`, `n_estimators`, `subsample`, `colsample_bytree`, `reg_lambda`, `reg_alpha`; 3 Random Forest configs; Linear Regression; 2 Seasonal Naive baselines; Direct 24h XGBoost) evaluated strictly on `validation` (`163` origins, `3,912` hours) | PASS |
| QA-02 | Test data isolated from tuning & selection | `test_tuning_pipeline_test_isolation_and_outputs` mutates all held-out test records (`4x + 500`) and confirms `validation_tuning_leaderboard.csv` and `frozen_selection.json` (`selected_trial_id`, `hyperparameters`) remain invariant (`held_out_test_used_for_selection=false`) | PASS |
| QA-03 | Documented validation-based selection rule & model freeze | Lowest validation `wape_pct` selected `xgb_lr05_d4_n400_sub85_l1` (`2.795%` WAPE, `8,340.35 kW` RMSE); configuration frozen and refitted on `train + validation` (`22,224` rows, `2012-01-08 00:00:00` to `2014-07-21 23:00:00`) prior to held-out testing | PASS |
| QA-04 | Recursive vs direct multi-horizon forecasting comparison | `xgboost_direct_24h` (`3.512%` validation WAPE, `9,980.74 kW` RMSE) vs recursive `xgb_lr05_d4_n400_sub85_l1` (`2.795%` WAPE, `8,340.35 kW` RMSE) evaluated on identical origins | PASS |
| QA-05 | Zero future actual observation leakage (recursive & direct) | Verified in `test_walk_forward_24h_zero_future_leakage` (all 5 recursive models) and `test_direct_multi_horizon_zero_future_leakage` (`np.array_equal` invariant to post-origin target mutations) | PASS |
| QA-06 | Held-out test evaluation & seasonal naive baseline comparison | Frozen `xgb_lr05_d4_n400_sub85_l1` evaluated once on untouched `test` (`2014-07-22 00:00:00` to `2014-12-31 23:00:00`, `163` origins / `3,912` hours) vs `seasonal_naive_24h` and `seasonal_naive_168h` | PASS |
| QA-07 | Subgroup, horizon-wise, peak magnitude & peak timing metrics | Horizon `1..24h`, hour-of-day `0..23`, weekday vs weekend, and meteorological season metrics persisted to `reports/tuning/test_*.csv`; math verified on exact fixtures in `test_subgroup_breakdowns_horizon_daytype_and_season` | PASS |
| QA-08 | Final artifacts, model card, report & 4 figures generated | `models/module_08/{final_model.joblib, frozen_selection.json, model_card.json, model_card.md}` and `reports/tuning/{model_comparison_report.md, *.csv, figures/*.png}` created cleanly | PASS |

---

## 2. Observed Held-Out Test Results (163 Origins, 3,912 Hours, Untouched Split)

| Rank | Model | MAE (kW) | RMSE (kW) | WAPE (%) | MAPE (%) | R² | Mean Abs Peak Err (kW) | Mean Abs Peak Timing Err (h) | Exact Peak Hour Match (%) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `xgb_lr05_d4_n400_sub85_l1` | 6,403.95 | 11,071.00 | 3.051% | 3.165% | 0.9827 | 8,768.04 | 0.877 | 38.04% |
| 2 | `seasonal_naive_24h` | 7,635.71 | 13,388.39 | 3.638% | 3.820% | 0.9746 | 10,295.86 | 0.822 | 52.76% |
| 3 | `seasonal_naive_168h` | 11,813.74 | 18,409.98 | 5.629% | 5.319% | 0.9521 | 18,455.53 | 0.994 | 47.24% |

- **Subgroup Test Accuracy (`xgb_lr05_d4_n400_sub85_l1`)**:
  - **Weekday** (`2,808` h): `3.238%` WAPE (`MAE = 6,799.74 kW`, `R² = 0.9794`)
  - **Weekend** (`1,104` h): `2.575%` WAPE (`MAE = 5,397.25 kW`, `R² = 0.9913`)
  - **Seasons**: Summer (`984` h, `2.786%` WAPE, `R² = 0.9905`), Autumn (`2,184` h, `2.960%` WAPE, `R² = 0.9869`), Winter (`744` h, `3.890%` WAPE, `R² = 0.8916`)
  - **Horizon Lead-Time**: Step 1h `2.435%` WAPE (`MAE = 3,093.80 kW`) -> Step 24h `4.143%` WAPE (`MAE = 6,909.95 kW`)

---

## 3. Execution Commands & Verification Summary

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
uv run python scripts/tune_and_evaluate.py
```

- `uv run ruff check .` -> `All checks passed!`
- `uv run ruff format --check .` -> `96 files already formatted`
- `uv run pytest -m unit -v` -> **`157 passed, 2 deselected in 44.36s`** (live-Docker integration tests deselected under `-m unit`)
- `uv run python scripts/tune_and_evaluate.py` -> exit code `0` (`selected_trial_id=xgb_lr05_d4_n400_sub85_l1`, `test_wape_pct=3.0513%`, `test_r2=0.9827`)
