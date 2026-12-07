# Recommended Cleaning & Preprocessing Rules (For Module 04)

These rules are derived directly from Module 03 profiling of the immutable raw dataset.

## 1. Confirmed Raw Data Integrity

- **Dimensions:** `140,256` rows x `370` customer columns (`2011-01-01 00:15:00` to `2015-01-01 00:00:00`).
- **Missing / Invalid Values:** `0` NaNs, `0` negatives, `0` infinities, `0` missing timestamps, `0` duplicate timestamps.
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

- **Empirical Finding:** Contrary to the generic UCI note claiming all years behave identically, **2011** DST dates (`2011-03-27`, `2011-10-30`) show near-normal load (`0.89x` and `0.91x`), whereas **2012–2014** exhibit severe spring-forward zero drops (`0.00x-0.03x`) and fall-back aggregation spikes (`1.72x-1.87x`) at `01:00–01:45`.
- **Rule:** Flag documented March `01:00–01:45` zero drops (2012–2014) and October `01:00–01:45` double-counted intervals (2012–2014) explicitly via audit flags; apply deterministic linear/adjacent-hour interpolation for March `01:00–01:45` and `0.5x` de-aggregation (or local-hour splitting) for October `01:00–01:45` in the processed modeling dataset while preserving raw values separately.

## 4. Unit Conversion & Hourly Aggregation

- **Rule:** Each raw 15-minute value is average power in **kW**. For 1-hour forecasting resolution:
  - **Hourly Energy (`kWh`):** `sum(4 intervals in kW) / 4.0`.
  - **Hourly Mean Power (`kW`):** `mean(4 intervals in kW)` (numerically equal to hourly `kWh` for a 1-hour step!).
- **Timestamp Alignment:** Note UCI intervals are end-of-interval labels (`2011-01-01 00:15:00` covers `00:00–00:15`, and `2015-01-01 00:00:00` is the final interval of `2014-12-31 23:00`). Use `label='left', closed='right'` (or shift by `-15min` prior to hourly resampling) so `00:15..01:00` maps cleanly to hour `00:00`.

## 5. Extreme Readings & Outliers

- **Rule:** Do **not** clip or remove high-load readings blindly. Large commercial/industrial meters (`MT_362`, `MT_370`, etc.) naturally exhibit high kW peaks. Distinguish genuine meter-scale regime shifts or March/October DST artifacts from legitimate load peaks.
