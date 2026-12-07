# Recommended Cleaning & Preprocessing Rules (For Module 04)

These rules are derived directly from Module 03 profiling of the immutable raw dataset.

## 1. Confirmed Raw Data Integrity

- **Dimensions:** `540,468` rows x `370` customer columns (`2011-01-01 00:15:00` to `2026-05-31 23:45:00`).
- **Missing / Invalid Values:** `788` NaNs, `96` negatives, `0` infinities, `59` missing timestamps, `48` duplicate timestamps.
- **Rule:** Preserve raw files in `data/raw/` untouched; write all cleaned outputs solely to `data/interim/` and `data/processed/`.

## 2. Customer Filtering & Window Alignment

- **Rule:** Filter to the reproducible candidate set selected in `customer_selection_report.md` and restrict the primary community modeling horizon to `2012-01-01 00:00:00`–`2014-12-31 23:45:00` (or `2011–2014` if restricting strictly to the `2011`-active subset) so pre-creation zero padding never biases averages or forecast models.

## 3. Daylight-Saving-Time (DST) Handling

| Date | Transition | 01:00-01:45 Mean (kW) | Surrounding Mean (kW) | Ratio | Zero Customers @ 01:15 |
| :--- | :--- | ---: | ---: | ---: | ---: |
| 2011-03-27 | spring_forward | 69,145.14 | 77,338.49 | 0.89x | 214/370 |
| 2011-10-30 | fall_back | 67,374.26 | 74,046.88 | 0.91x | 210/370 |
| 2012-03-25 | spring_forward | 4,287.09 | 130,095.73 | 0.03x | 250/370 |
| 2012-10-28 | fall_back | 239,581.98 | 131,574.06 | 1.82x | 44/370 |
| 2013-03-31 | spring_forward | 4,369.79 | 135,803.44 | 0.03x | 241/370 |
| 2013-10-27 | fall_back | 248,856.39 | 144,795.99 | 1.72x | 26/370 |
| 2014-03-30 | spring_forward | 454.48 | 137,976.73 | 0.00x | 252/370 |
| 2014-10-26 | fall_back | 267,445.09 | 142,793.44 | 1.87x | 4/370 |
| 2015-03-29 | spring_forward | 126,834.05 | 133,784.90 | 0.95x | 34/370 |
| 2015-10-25 | fall_back | 145,386.67 | 151,375.88 | 0.96x | 2/370 |
| 2016-03-27 | spring_forward | 128,968.84 | 136,066.50 | 0.95x | 5/370 |
| 2016-10-30 | fall_back | 123,658.20 | 128,376.36 | 0.96x | 3/370 |
| 2017-03-26 | spring_forward | 140,312.12 | 147,135.57 | 0.95x | 34/370 |
| 2017-10-29 | fall_back | 142,738.05 | 151,039.00 | 0.94x | 3/370 |
| 2018-03-25 | spring_forward | 131,262.24 | 137,778.73 | 0.95x | 34/370 |
| 2018-10-28 | fall_back | 117,593.03 | 123,532.33 | 0.95x | 29/370 |
| 2019-03-31 | spring_forward | 130,594.15 | 138,349.40 | 0.94x | 35/370 |
| 2019-10-27 | fall_back | 145,771.21 | 157,173.33 | 0.93x | 4/370 |
| 2020-03-29 | spring_forward | 132,490.41 | 141,124.60 | 0.94x | 35/370 |
| 2020-10-25 | fall_back | 176,378.38 | 192,358.06 | 0.92x | 28/370 |
| 2021-03-28 | spring_forward | 135,303.20 | 145,503.06 | 0.93x | 8/370 |
| 2021-10-31 | fall_back | 157,269.16 | 172,017.97 | 0.91x | 30/370 |
| 2022-03-27 | spring_forward | 136,301.81 | 144,565.32 | 0.94x | 3/370 |
| 2022-10-30 | fall_back | 179,543.50 | 187,976.69 | 0.96x | 2/370 |
| 2023-03-26 | spring_forward | 121,654.79 | 130,216.57 | 0.93x | 8/370 |
| 2023-10-29 | fall_back | 163,469.04 | 169,965.01 | 0.96x | 27/370 |
| 2024-03-31 | spring_forward | 142,084.29 | 148,555.50 | 0.96x | 5/370 |
| 2024-10-27 | fall_back | 174,563.70 | 195,518.39 | 0.89x | 30/370 |
| 2025-03-30 | spring_forward | 166,751.87 | 174,595.44 | 0.96x | 34/370 |
| 2025-10-26 | fall_back | 162,549.64 | 171,253.30 | 0.95x | 4/370 |
| 2026-03-29 | spring_forward | 131,213.44 | 139,695.25 | 0.94x | 36/370 |

- **Empirical Finding:** Contrary to the generic UCI note claiming all years behave identically, **2011** DST dates (`2011-03-27`, `2011-10-30`) show near-normal load (`0.89x` and `0.91x`), whereas **2012–2014** exhibit severe spring-forward zero drops (`0.00x-0.96x`) and fall-back aggregation spikes (`0.89x-1.87x`) at `01:00–01:45`.
- **Rule:** Flag documented March `01:00–01:45` zero drops (2012–2014) and October `01:00–01:45` double-counted intervals (2012–2014) explicitly via audit flags; apply deterministic linear/adjacent-hour interpolation for March `01:00–01:45` and `0.5x` de-aggregation (or local-hour splitting) for October `01:00–01:45` in the processed modeling dataset while preserving raw values separately.

## 4. Unit Conversion & Hourly Aggregation

- **Rule:** Each raw 15-minute value is average power in **kW**. For 1-hour forecasting resolution:
  - **Hourly Energy (`kWh`):** `sum(4 intervals in kW) / 4.0`.
  - **Hourly Mean Power (`kW`):** `mean(4 intervals in kW)` (numerically equal to hourly `kWh` for a 1-hour step!).
- **Timestamp Alignment:** Note UCI intervals are end-of-interval labels (`2011-01-01 00:15:00` covers `00:00–00:15`, and `2015-01-01 00:00:00` is the final interval of `2014-12-31 23:00`). Use `label='left', closed='right'` (or shift by `-15min` prior to hourly resampling) so `00:15..01:00` maps cleanly to hour `00:00`.

## 5. Extreme Readings & Outliers

- **Rule:** Do **not** clip or remove high-load readings blindly. Large commercial/industrial meters (`MT_362`, `MT_370`, etc.) naturally exhibit high kW peaks. Distinguish genuine meter-scale regime shifts or March/October DST artifacts from legitimate load peaks.
