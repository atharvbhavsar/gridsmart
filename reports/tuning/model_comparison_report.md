# Module 08 — Hyperparameter Tuning & Held-Out Test Evaluation Report

## 1. Validation Tuning Decision Rule & Search Budget

- **Selection Rule**: Minimum validation wape_pct, tie-breaking by rmse_kw, mean_abs_peak_magnitude_error_kw, mean_abs_peak_timing_error_hours, mae_kw
- **Candidates Evaluated (Train/Val Only)**: 17 trials (10 XGBoost configs, 3 Random Forest configs, Linear Regression, 2 Seasonal Naive baselines, plus Direct 24h XGBoost comparison)
- **Selected & Frozen Model**: `xgboost_direct_24h` (validation WAPE = 9.435%)
- **Retrain Policy Before Final Test**: `retrain_on_train_val=True`
- **Held-Out Test Leakage Guard**: Candidate selection and hyperparameter freezing completed strictly before accessing held-out test records.

## 2. Validation Tuning Leaderboard (Top 10 + Baselines)

| Rank | Trial ID | Family | Mode | MAE (kW) | RMSE (kW) | WAPE (%) | Peak Err (kW) | Peak Timing (h) |
|---:|---|---|---|---:|---:|---:|---:|---:|
| 1 | `xgboost_direct_24h` | `xgboost_direct` | `direct_multi_horizon` | 20,799.69 | 31,787.32 | 9.435% | 32,100.01 | 1.587 |
| 2 | `xgb_lr05_d8_n350_sub80_l5` | `xgboost` | `recursive` | 21,198.94 | 33,411.06 | 9.616% | 32,613.39 | 1.446 |
| 3 | `rf_n150_d16_leaf2` | `random_forest` | `recursive` | 21,408.70 | 33,035.96 | 9.711% | 32,848.38 | 1.488 |
| 4 | `rf_n150_d16_leaf4` | `random_forest` | `recursive` | 21,421.70 | 33,237.41 | 9.717% | 32,815.06 | 1.492 |
| 5 | `xgb_lr03_d7_n500_sub80_l5` | `xgboost` | `recursive` | 21,792.01 | 34,267.64 | 9.885% | 33,461.38 | 1.406 |
| 6 | `rf_n150_d12_leaf4` | `random_forest` | `recursive` | 21,919.54 | 33,796.93 | 9.943% | 33,631.48 | 1.445 |
| 7 | `xgb_lr04_d6_n600_sub90_l3` | `xgboost` | `recursive` | 22,081.02 | 34,804.13 | 10.016% | 33,925.66 | 1.454 |
| 8 | `xgb_lr08_d6_n250_sub85_l2` | `xgboost` | `recursive` | 22,325.81 | 35,013.22 | 10.127% | 34,240.09 | 1.423 |
| 9 | `xgb_lr05_d5_n450_sub80_l2` | `xgboost` | `recursive` | 22,397.59 | 34,873.24 | 10.160% | 34,252.19 | 1.458 |
| 10 | `xgb_lr05_d6_n400_sub85_l1` | `xgboost` | `recursive` | 22,502.62 | 35,205.70 | 10.207% | 34,732.43 | 1.442 |
| 15 | `seasonal_naive_24h` | `seasonal_naive` | `seasonal_naive` | 26,294.39 | 41,520.57 | 11.927% | 40,185.45 | 1.698 |
| 16 | `seasonal_naive_168h` | `seasonal_naive` | `seasonal_naive` | 30,870.98 | 45,795.62 | 14.003% | 46,107.58 | 1.653 |

## 3. Held-Out Test Comparison (2024-04-03 00:00:00 to 2026-05-31 23:00:00)

| Rank | Model | MAE (kW) | RMSE (kW) | WAPE (%) | MAPE (%) | R² | Peak Err (kW) | Peak Timing (h) | Exact Peak (%) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `xgboost_direct_24h` | 20,087.47 | 30,343.15 | 8.998% | 8.314% | 0.8844 | 31,324.22 | 1.798 | 21.17% |
| 2 | `seasonal_naive_24h` | 25,641.57 | 39,630.78 | 11.486% | 10.587% | 0.8028 | 39,374.75 | 1.648 | 27.88% |
| 3 | `seasonal_naive_168h` | 31,720.13 | 47,064.01 | 14.209% | 13.324% | 0.7219 | 47,968.49 | 1.624 | 27.88% |

## 4. Held-Out Test Subgroup Analysis (Selected Model)

### Weekday vs Weekend

| Day Type | Hours | MAE (kW) | RMSE (kW) | WAPE (%) | R² |
|---|---:|---:|---:|---:|---:|
| Weekday | 13512 | 20,156.34 | 30,270.34 | 9.024% | 0.8860 |
| Weekend | 5424 | 19,915.91 | 30,523.78 | 8.934% | 0.8804 |

### Meteorological Seasons

| Season | Hours | MAE (kW) | RMSE (kW) | WAPE (%) | R² |
|---|---:|---:|---:|---:|---:|
| Winter | 4320 | 12,824.81 | 18,727.98 | 6.538% | 0.9105 |
| Spring | 5832 | 15,996.97 | 23,136.62 | 7.813% | 0.8872 |
| Summer | 4416 | 28,652.75 | 41,853.99 | 10.634% | 0.8665 |
| Autumn | 4368 | 24,072.41 | 34,041.28 | 10.559% | 0.8493 |

### Horizon Lead-Time Drift

- **Horizon Step 1h**: MAE = 8,378.48 kW, WAPE = 5.868%
- **Horizon Step 24h**: MAE = 14,265.88 kW, WAPE = 7.626%

## 5. Generated Figures

- `reports/tuning/figures/01_validation_tuning_trials.png`
- `reports/tuning/figures/02_test_actual_vs_predicted.png`
- `reports/tuning/figures/03_test_residual_analysis.png`
- `reports/tuning/figures/04_test_horizon_and_subgroup_errors.png`
