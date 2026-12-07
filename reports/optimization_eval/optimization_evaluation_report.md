# Module 13 — Optimization Evaluation Report (Forecast-Aware vs Realized)

> [!NOTE]
> All deployable schedules (`greedy`, `milp`) were generated strictly from Module 09 
> predicted background demand `B_pred[t]` without accessing future actual demand. 
> `milp_oracle_reference` uses future actual demand as a non-deployable research ceiling.

## 1. Summary by Flexibility Scenario & Method

| Scenario Level | Method | Deployable | Cases | Mean Expected Red (kW) | Mean Realized Red (kW) | Mean Shifted (kWh) | Realized LF | Mean Solve (s) |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `high` | `greedy` | `True` | 6 | 3,915.25 | 3,036.20 | 43,359.30 | 0.7158 | 0.0006 |
| `high` | `milp` | `True` | 6 | 3,915.25 | 1,805.49 | 7,013.58 | 0.7116 | 0.0483 |
| `high` | `original` | `True` | 6 | 0.00 | 0.00 | 0.00 | 0.7080 | 0.0000 |
| `high` | `milp_oracle_reference` | `False` | 6 | 1,195.63 | 3,430.30 | 5,751.58 | 0.7173 | 0.0208 |
| `limited_flexibility` | `greedy` | `True` | 6 | 0.00 | 0.00 | 0.00 | 0.7075 | 0.0001 |
| `limited_flexibility` | `milp` | `True` | 6 | 0.00 | 0.00 | 0.00 | 0.7075 | 0.0024 |
| `limited_flexibility` | `original` | `True` | 6 | 0.00 | 0.00 | 0.00 | 0.7075 | 0.0000 |
| `limited_flexibility` | `milp_oracle_reference` | `False` | 6 | 0.00 | 0.00 | 0.00 | 0.7075 | 0.0023 |
| `low` | `greedy` | `True` | 6 | 1,234.41 | 1,375.01 | 13,720.44 | 0.7108 | 0.0002 |
| `low` | `milp` | `True` | 6 | 1,234.41 | 583.83 | 2,479.07 | 0.7086 | 0.0156 |
| `low` | `original` | `True` | 6 | 0.00 | 0.00 | 0.00 | 0.7075 | 0.0000 |
| `low` | `milp_oracle_reference` | `False` | 6 | 293.36 | 1,425.63 | 2,235.23 | 0.7110 | 0.0124 |
| `medium` | `greedy` | `True` | 6 | 2,344.67 | 2,150.34 | 26,169.99 | 0.7130 | 0.0004 |
| `medium` | `milp` | `True` | 6 | 2,344.67 | 1,139.05 | 4,037.79 | 0.7099 | 0.0246 |
| `medium` | `original` | `True` | 6 | 0.00 | 0.00 | 0.00 | 0.7077 | 0.0000 |
| `medium` | `milp_oracle_reference` | `False` | 6 | 826.11 | 2,393.76 | 3,931.97 | 0.7139 | 0.0158 |

## 2. Forecast Error & Realized Benefit by Held-Out Test Day (High Flexibility)

| Date | Category | Forecast WAPE (%) | Method | Expected Red (kW) | Realized Red (kW) | Realized - Expected Gap (kW) |
|---|---|---:|---|---:|---:|---:|
| `2014-07-22` | `opening_summer` | 1.61% | `greedy` | 3,958.84 | 3,994.06 | +35.22 |
| `2014-07-22` | `opening_summer` | 1.61% | `milp` | 3,958.84 | 3,994.06 | +35.22 |
| `2014-07-22` | `opening_summer` | 1.61% | `milp_oracle_reference` | 429.53 | 3,994.06 | +3,564.53 |
| `2014-08-08` | `high_demand_accurate` | 1.88% | `greedy` | 3,848.17 | 3,122.15 | -726.02 |
| `2014-08-08` | `high_demand_accurate` | 1.88% | `milp` | 3,848.17 | 2,439.94 | -1,408.23 |
| `2014-08-08` | `high_demand_accurate` | 1.88% | `milp_oracle_reference` | 2,645.87 | 3,362.24 | +716.37 |
| `2014-08-26` | `peak_demand_day` | 5.46% | `greedy` | 3,994.06 | 3,994.06 | +0.00 |
| `2014-08-26` | `peak_demand_day` | 5.46% | `milp` | 3,994.06 | 3,994.06 | +0.00 |
| `2014-08-26` | `peak_demand_day` | 5.46% | `milp_oracle_reference` | 619.22 | 3,994.06 | +3,374.84 |
| `2014-09-24` | `median_normal_day` | 2.84% | `greedy` | 3,848.17 | 2,190.85 | -1,657.32 |
| `2014-09-24` | `median_normal_day` | 2.84% | `milp` | 3,848.17 | -238.69 | -4,086.86 |
| `2014-09-24` | `median_normal_day` | 2.84% | `milp_oracle_reference` | 2,580.46 | 2,831.65 | +251.19 |
| `2014-10-23` | `forecast_error_day` | 8.68% | `greedy` | 3,848.17 | 2,190.85 | -1,657.32 |
| `2014-10-23` | `forecast_error_day` | 8.68% | `milp` | 3,848.17 | 0.00 | -3,848.17 |
| `2014-10-23` | `forecast_error_day` | 8.68% | `milp_oracle_reference` | 180.55 | 2,831.65 | +2,651.10 |
| `2014-12-25` | `holiday_anomaly_day` | 76.04% | `greedy` | 3,994.06 | 2,725.23 | -1,268.83 |
| `2014-12-25` | `holiday_anomaly_day` | 76.04% | `milp` | 3,994.06 | 643.59 | -3,350.47 |
| `2014-12-25` | `holiday_anomaly_day` | 76.04% | `milp_oracle_reference` | 718.18 | 3,568.13 | +2,849.95 |

## 3. Critical Scientific Findings & Limitations

- **Zero-Improvement / Limited-Flexibility Cases (`|realized_red| <= 1e-4 kW`)**: 8 case(s) out of 24 MILP runs (expected under zero-slack `limited_flexibility`, where `shifted_energy_kwh = 0.0`).
- **Forecast-Error Degraded Benefit (`realized < expected` by >1 kW)**: 14 case(s) where prediction errors shifted loads suboptimally relative to actual background peaks.
- **Negative Realized Benefit Cases (`realized_red < 0 kW`)**: 1 case(s) where forecast error shifted load onto the true actual peak hour, worsening realized peak vs original.
- **Energy Conservation & Feasibility**: `energy_preserved=True` on `96/96` runs and `constraint_violations=0` on `96/96` runs.

## 4. Comparative Figures

- `reports/optimization_eval/figures/01_forecast_vs_realized_peak_reduction.png`
- `reports/optimization_eval/figures/02_method_comparison_by_day.png`
- `reports/optimization_eval/figures/03_forecast_error_and_shifted_energy.png`
- `reports/optimization_eval/figures/04_realized_daily_load_curves.png`
