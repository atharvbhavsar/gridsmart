# Module 07 — Forecasting Model Training & Walk-Forward Validation Report

## 1. Chronological Dataset Splits & Isolation Policy

- **Target**: `avg_power_kw` (kW)
- **Horizon**: 24 hours (complete daily origins)
- **Training Split**: 2012-01-08 00:00:00 to 2014-02-08 23:00:00 (18,312 rows)
- **Validation Split**: 2014-02-09 00:00:00 to 2014-07-21 23:00:00 (3,912 rows, 163 complete 24h windows)
- **Held-Out Test Split Untouched**: `True`

## 2. Walk-Forward Validation Model Comparison

Ranked ascending by `wape_pct` (all models evaluated over identical 163 complete 24h recursive origins):

| Rank | Model | MAE (kW) | RMSE (kW) | WAPE (%) | MAPE (%) | R² | Mean Abs Peak Err (kW) | Mean Abs Peak Timing Err (h) | Exact Peak Hour Match (%) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `xgboost` | 5541.226 | 8620.637 | 2.891 | 2.611 | 0.9857 | 9820.396 | 1.043 | 48.47% |
| 2 | `random_forest` | 5848.005 | 9365.217 | 3.051 | 2.735 | 0.9832 | 10564.251 | 1.123 | 44.17% |
| 3 | `seasonal_naive_24h` | 5874.695 | 8945.095 | 3.065 | 2.977 | 0.9846 | 8438.704 | 1.129 | 44.17% |
| 4 | `linear_regression` | 7032.642 | 10179.968 | 3.669 | 3.652 | 0.9801 | 9760.851 | 1.687 | 41.72% |
| 5 | `seasonal_naive_168h` | 12255.315 | 21479.715 | 6.394 | 5.343 | 0.9114 | 21866.826 | 1.264 | 46.63% |

## 3. Best Validation Model Summary

- **Selected Model (Validation Only)**: `xgboost`
- **Validation Accuracy**: MAE = 5541.226 kW, RMSE = 8620.637 kW, WAPE = 2.891%, R² = 0.9857
- **Peak Demand Accuracy**: Mean Abs Peak Error = 9820.396 kW, Mean Abs Timing Error = 1.043 h, Exact Peak Hour Match = 48.47%
- **Highest / Lowest Error Hour (xgboost)**: Hour 17:00 (MAE 10162.334 kW) vs Hour 03:00 (MAE 1899.907 kW)

## 4. Generated Evaluation Figures

- `reports/forecasting/figures/01_model_comparison_wape_peak.png`
- `reports/forecasting/figures/02_actual_vs_predicted_sample_weeks.png`
- `reports/forecasting/figures/03_residual_analysis.png`
- `reports/forecasting/figures/04_hourly_and_daily_errors.png`
