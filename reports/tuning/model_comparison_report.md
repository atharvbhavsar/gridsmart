# Module 08 — Hyperparameter Tuning & Held-Out Test Evaluation Report

## 1. Validation Tuning Decision Rule & Search Budget

- **Selection Rule**: Minimum validation wape_pct, tie-breaking by rmse_kw, mean_abs_peak_magnitude_error_kw, mean_abs_peak_timing_error_hours, mae_kw
- **Candidates Evaluated (Train/Val Only)**: 17 trials (10 XGBoost configs, 3 Random Forest configs, Linear Regression, 2 Seasonal Naive baselines, plus Direct 24h XGBoost comparison)
- **Selected & Frozen Model**: `xgb_lr05_d4_n400_sub85_l1` (validation WAPE = 2.795%)
- **Retrain Policy Before Final Test**: `retrain_on_train_val=True`
- **Held-Out Test Leakage Guard**: Candidate selection and hyperparameter freezing completed strictly before accessing held-out test records.

## 2. Validation Tuning Leaderboard (Top 10 + Baselines)

| Rank | Trial ID | Family | Mode | MAE (kW) | RMSE (kW) | WAPE (%) | Peak Err (kW) | Peak Timing (h) |
|---:|---|---|---|---:|---:|---:|---:|---:|
| 1 | `xgb_lr05_d4_n400_sub85_l1` | `xgboost` | `recursive` | 5,356.25 | 8,340.35 | 2.795% | 8,600.69 | 0.945 |
| 2 | `xgb_lr08_d4_n300_sub90_l1` | `xgboost` | `recursive` | 5,370.99 | 8,254.04 | 2.802% | 8,967.23 | 1.006 |
| 3 | `xgb_lr04_d6_n600_sub90_l3` | `xgboost` | `recursive` | 5,380.05 | 8,404.50 | 2.807% | 9,437.36 | 1.000 |
| 4 | `xgb_lr03_d5_n600_sub80_l5` | `xgboost` | `recursive` | 5,473.18 | 8,504.92 | 2.856% | 9,498.67 | 0.908 |
| 5 | `xgb_lr03_d7_n500_sub80_l5` | `xgboost` | `recursive` | 5,484.44 | 8,590.84 | 2.861% | 9,808.04 | 1.012 |
| 6 | `xgb_lr05_d8_n350_sub80_l5` | `xgboost` | `recursive` | 5,516.63 | 8,546.60 | 2.878% | 9,474.26 | 1.031 |
| 7 | `xgb_lr05_d5_n450_sub80_l2` | `xgboost` | `recursive` | 5,527.91 | 8,672.11 | 2.884% | 9,950.15 | 1.006 |
| 8 | `xgb_lr03_d6_n500_sub85_l1` | `xgboost` | `recursive` | 5,537.61 | 8,608.57 | 2.889% | 9,946.56 | 0.951 |
| 9 | `xgb_lr05_d6_n400_sub85_l1` | `xgboost` | `recursive` | 5,541.23 | 8,620.64 | 2.891% | 9,820.40 | 1.043 |
| 10 | `xgb_lr08_d6_n250_sub85_l2` | `xgboost` | `recursive` | 5,588.61 | 8,763.11 | 2.916% | 9,872.45 | 1.031 |
| 14 | `seasonal_naive_24h` | `seasonal_naive` | `seasonal_naive` | 5,874.69 | 8,945.09 | 3.065% | 8,438.70 | 1.129 |
| 15 | `xgboost_direct_24h` | `xgboost_direct` | `direct_multi_horizon` | 6,731.16 | 9,980.74 | 3.512% | 9,841.76 | 1.294 |
| 17 | `seasonal_naive_168h` | `seasonal_naive` | `seasonal_naive` | 12,255.32 | 21,479.71 | 6.394% | 21,866.83 | 1.264 |

## 3. Held-Out Test Comparison (2014-07-22 00:00:00 to 2014-12-31 23:00:00)

| Rank | Model | MAE (kW) | RMSE (kW) | WAPE (%) | MAPE (%) | R² | Peak Err (kW) | Peak Timing (h) | Exact Peak (%) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `xgb_lr05_d4_n400_sub85_l1` | 6,403.95 | 11,071.00 | 3.051% | 3.165% | 0.9827 | 8,768.04 | 0.877 | 38.04% |
| 2 | `seasonal_naive_24h` | 7,635.71 | 13,388.39 | 3.638% | 3.820% | 0.9746 | 10,295.86 | 0.822 | 52.76% |
| 3 | `seasonal_naive_168h` | 11,813.74 | 18,409.98 | 5.629% | 5.319% | 0.9521 | 18,455.53 | 0.994 | 47.24% |

## 4. Held-Out Test Subgroup Analysis (Selected Model)

### Weekday vs Weekend

| Day Type | Hours | MAE (kW) | RMSE (kW) | WAPE (%) | R² |
|---|---:|---:|---:|---:|---:|
| Weekday | 2808 | 6,799.74 | 12,144.10 | 3.238% | 0.9794 |
| Weekend | 1104 | 5,397.25 | 7,694.37 | 2.575% | 0.9913 |

### Meteorological Seasons

| Season | Hours | MAE (kW) | RMSE (kW) | WAPE (%) | R² |
|---|---:|---:|---:|---:|---:|
| Winter | 744 | 6,598.20 | 16,914.28 | 3.890% | 0.8916 |
| Summer | 984 | 6,878.00 | 9,794.80 | 2.786% | 0.9905 |
| Autumn | 2184 | 6,124.19 | 8,880.20 | 2.960% | 0.9869 |

### Horizon Lead-Time Drift

- **Horizon Step 1h**: MAE = 3,093.80 kW, WAPE = 2.435%
- **Horizon Step 24h**: MAE = 6,909.95 kW, WAPE = 4.143%

## 5. Generated Figures

- `reports/tuning/figures/01_validation_tuning_trials.png`
- `reports/tuning/figures/02_test_actual_vs_predicted.png`
- `reports/tuning/figures/03_test_residual_analysis.png`
- `reports/tuning/figures/04_test_horizon_and_subgroup_errors.png`
