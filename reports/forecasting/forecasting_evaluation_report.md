# Module 07 — Forecasting Model Training & Walk-Forward Validation Report

## 1. Chronological Dataset Splits & Isolation Policy

- **Target**: `avg_power_kw` (kW)
- **Horizon**: 24 hours (complete daily origins)
- **Training Split**: 2012-01-08 00:00:00 to 2022-02-03 23:00:00 (88,320 rows)
- **Validation Split**: 2022-02-04 00:00:00 to 2024-04-02 23:00:00 (18,936 rows, 789 complete 24h windows)
- **Held-Out Test Split Untouched**: `True`

## 2. Walk-Forward Validation Model Comparison

Ranked ascending by `wape_pct` (all models evaluated over identical 789 complete 24h recursive origins):

| Rank | Model | MAE (kW) | RMSE (kW) | WAPE (%) | MAPE (%) | R² | Mean Abs Peak Err (kW) | Mean Abs Peak Timing Err (h) | Exact Peak Hour Match (%) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `random_forest` | 21371.986 | 33120.767 | 9.694 | 8.993 | 0.8676 | 32702.371 | 1.480 | 27.25% |
| 2 | `xgboost` | 22502.620 | 35205.703 | 10.207 | 9.386 | 0.8505 | 34732.432 | 1.442 | 26.36% |
| 3 | `seasonal_naive_24h` | 26294.391 | 41520.568 | 11.927 | 10.814 | 0.7920 | 40185.448 | 1.698 | 29.02% |
| 4 | `seasonal_naive_168h` | 30870.980 | 45795.618 | 14.003 | 13.174 | 0.7470 | 46107.582 | 1.653 | 28.52% |
| 5 | `linear_regression` | 36842.007 | 50668.621 | 16.712 | 16.703 | 0.6902 | 49149.588 | 3.127 | 5.45% |

## 3. Best Validation Model Summary

- **Selected Model (Validation Only)**: `random_forest`
- **Validation Accuracy**: MAE = 21371.986 kW, RMSE = 33120.767 kW, WAPE = 9.694%, R² = 0.8676
- **Peak Demand Accuracy**: Mean Abs Peak Error = 32702.371 kW, Mean Abs Timing Error = 1.480 h, Exact Peak Hour Match = 27.25%
- **Highest / Lowest Error Hour (random_forest)**: Hour 16:00 (MAE 35575.420 kW) vs Hour 03:00 (MAE 6570.966 kW)

## 4. Generated Evaluation Figures

- `reports/forecasting/figures/01_model_comparison_wape_peak.png`
- `reports/forecasting/figures/02_actual_vs_predicted_sample_weeks.png`
- `reports/forecasting/figures/03_residual_analysis.png`
- `reports/forecasting/figures/04_hourly_and_daily_errors.png`
