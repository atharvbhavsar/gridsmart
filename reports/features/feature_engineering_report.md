# Feature Engineering Report — Module 06

- **Generated (UTC):** 2026-12-07T16:55:01.578948+00:00
- **Dataset ID:** `uci_eld_2012_2026_extended_v1` | **Feature Version:** `1.0.0`
- **Target Variable:** `avg_power_kw` (`kW`)
- **Total Engineered Features:** `27`
- **Warm-up / Insufficient History Dropped:** `168` rows (`2012-01-01 00:00:00` to `2012-01-07 23:00:00`)
- **Retained Feature Rows:** `126,192`
- **Exogenous Features:** None added (no verified aligned weather/holiday/occupancy dataset).

## 1. Chronological Splits (70 / 15 / 15)

| Split | Rows | Complete 24h Windows | Start Timestamp | End Timestamp | Mean Target (kW) | Max Target (kW) |
| :--- | ---: | ---: | :--- | :--- | ---: | ---: |
| train | 88,320 | 3,680 | 2012-01-08 00:00:00 | 2022-02-03 23:00:00 | 207,295.97 | 537,923.48 |
| validation | 18,936 | 789 | 2022-02-04 00:00:00 | 2024-04-02 23:00:00 | 220,458.46 | 570,896.99 |
| test | 18,936 | 789 | 2024-04-03 00:00:00 | 2026-05-31 23:00:00 | 223,237.43 | 583,577.64 |

## 2. Feature Data Dictionary

| Feature | Category | Dtype | Unit | Lookback (h) | Description |
| :--- | :--- | :--- | :--- | ---: | :--- |
| `hour_of_day` | calendar | `int32` | hour (0-23) | 0 | Hour of day extracted from interval start timestamp (Europe/Lisbon). |
| `day_of_week` | calendar | `int32` | day_index (0=Mon..6=Sun) | 0 | ISO day of week index (0=Monday through 6=Sunday). |
| `month` | calendar | `int32` | month (1-12) | 0 | Calendar month of year (1=January through 12=December). |
| `is_weekend` | calendar | `int32` | binary (0/1) | 0 | Indicator equal to 1 for Saturday/Sunday and 0 for weekdays. |
| `hour_sin` | cyclical | `float64` | dimensionless [-1, 1] | 0 | Sine encoding of 24-hour daily cycle: sin(2*pi*hour_of_day/24). |
| `hour_cos` | cyclical | `float64` | dimensionless [-1, 1] | 0 | Cosine encoding of 24-hour daily cycle: cos(2*pi*hour_of_day/24). |
| `dow_sin` | cyclical | `float64` | dimensionless [-1, 1] | 0 | Sine encoding of 7-day weekly cycle: sin(2*pi*day_of_week/7). |
| `dow_cos` | cyclical | `float64` | dimensionless [-1, 1] | 0 | Cosine encoding of 7-day weekly cycle: cos(2*pi*day_of_week/7). |
| `lag_1h` | lag | `float64` | kW | 1 | Community hourly average power at exact timestamp t - 1 hour(s). |
| `lag_2h` | lag | `float64` | kW | 2 | Community hourly average power at exact timestamp t - 2 hour(s). |
| `lag_24h` | lag | `float64` | kW | 24 | Community hourly average power at exact timestamp t - 24 hour(s). |
| `lag_48h` | lag | `float64` | kW | 48 | Community hourly average power at exact timestamp t - 48 hour(s). |
| `lag_168h` | lag | `float64` | kW | 168 | Community hourly average power at exact timestamp t - 168 hour(s). |
| `rolling_mean_24h` | rolling | `float64` | kW | 24 | Shifted rolling mean of hourly avg_power_kw over t-24h .. t-1h (excludes current target). |
| `rolling_std_24h` | rolling | `float64` | kW | 24 | Shifted rolling sample std of hourly avg_power_kw over t-24h .. t-1h. |
| `rolling_min_24h` | rolling | `float64` | kW | 24 | Shifted rolling minimum of hourly avg_power_kw over t-24h .. t-1h. |
| `rolling_max_24h` | rolling | `float64` | kW | 24 | Shifted rolling maximum of hourly avg_power_kw over t-24h .. t-1h. |
| `rolling_mean_168h` | rolling | `float64` | kW | 168 | Shifted rolling mean of hourly avg_power_kw over t-168h .. t-1h (excludes current target). |
| `rolling_std_168h` | rolling | `float64` | kW | 168 | Shifted rolling sample std of hourly avg_power_kw over t-168h .. t-1h. |
| `rolling_min_168h` | rolling | `float64` | kW | 168 | Shifted rolling minimum of hourly avg_power_kw over t-168h .. t-1h. |
| `rolling_max_168h` | rolling | `float64` | kW | 168 | Shifted rolling maximum of hourly avg_power_kw over t-168h .. t-1h. |
| `lag_1h_is_complete_hour` | quality | `int32` | binary (0/1) | 1 | Whether hour t-1h had all 4 expected 15-min intervals. |
| `lag_1h_completeness_ratio` | quality | `float64` | ratio (0-1] | 1 | Observed-to-expected 15-min interval ratio at hour t-1h. |
| `lag_1h_imputed_cell_count` | quality | `int32` | count | 1 | Number of causally imputed customer cells during hour t-1h. |
| `lag_1h_dst_adjusted_intervals` | quality | `int32` | count | 1 | Number of DST-adjusted 15-min intervals during hour t-1h. |
| `rolling_24h_imputed_cells` | quality | `float64` | count | 24 | Sum of imputed_cell_count across t-24h .. t-1h. |
| `rolling_24h_complete_hours` | quality | `float64` | count | 24 | Count of complete hours across t-24h .. t-1h. |
