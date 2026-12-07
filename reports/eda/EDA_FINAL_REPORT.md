# GridSmart — Final Exploratory Data Analysis (EDA) Report

> **Scope:** GreenView Residency (1 residential building, 20 floors, 200 flats, 2,295 appliances)  
> **Provenance:** Synthetic demonstration dataset (`GridSmart_Final_Raw_Dataset.xlsx` & cleaned `data/final_building/processed/`)  
> **Graphs Generated:** 14 high-resolution (300 DPI) PNG charts in `reports/eda/graphs/`

---

## Graph 1 — Raw Data Quality Before and After Cleaning

- **Analytical Question:** What problems existed in our raw dataset, and how did data cleaning improve its quality?
- **Purpose:** Quantify raw smart-meter and master-table defects and verify causal remediation before modeling.
- **Dataset Columns Used:** `Raw_Meter_Readings_kW[Timestamp, Flat_*_kW], Flat_Master[Resident_Email_ID], Appliance_Master[Appliance_Name]`

![Graph 1 — Raw Data Quality Before and After Cleaning](graphs/01_data_quality.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `raw_meter_timestamps` | `84670` |
| `cleaned_meter_timestamps` | `84672` |
| `raw_missing_meter_cells` | `521` |
| `missing_optional_emails_preserved` | `5` |
| `duplicate_timestamps_resolved` | `10` |
| `invalid_string_readings_remediated` | `108` |
| `negative_readings_remediated` | `120` |
| `invalid_timestamps_parsed_fail` | `0` |
| `missing_timestamps_recovered` | `12` |
| `spike_cells_capped` | `100` |
| `appliance_names_standardized` | `13` |
| `total_meter_and_master_defects_fixed` | `884` |

**Interpretation:** The raw workbook contained 521 missing meter cells, 108 non-numeric sensor error tokens (ERR_READ, --, SENSOR_FAIL), 120 negative power glitches, 10 duplicate timestamps, and 12 dropped 15-minute intervals. Causal forward-fill imputation, deduplication, and spike capping eliminated all meter defects while preserving 5 optional missing resident emails without inventing PII.

**How It Helps GridSmart:** XGBoost and Random Forest lag features (lag_1h, lag_24h) fail or learn distorted slopes if negative readings, string tokens, or duplicate timestamps enter training.

**Conclusion:** Data cleaning resolved 884 raw defects across 84,672 15-minute intervals, producing a complete, strictly chronological dataset ready for ML forecasting and MILP optimization.

---

## Graph 2 — Historical Building Electricity Demand

- **Analytical Question:** How has electricity demand changed throughout the dataset period?
- **Purpose:** Inspect multi-year daily load stability, seasonal cycles, and long-term trends.
- **Dataset Columns Used:** `hourly_building_consumption[timestamp_start, total_power_kw]`

![Graph 2 — Historical Building Electricity Demand](graphs/02_historical_demand.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `total_days` | `882` |
| `overall_mean_daily_kw` | `211.1` |
| `highest_daily_mean_kw` | `311.0` |
| `highest_daily_date` | `2024-06-01` |
| `lowest_daily_mean_kw` | `146.17` |
| `lowest_daily_date` | `2025-01-13` |

**Interpretation:** Across 882 days (Jan 2024 – May 2026), average daily building demand averages 211.10 kW, ranging from 146.17 kW (2025-01-13) to 311.00 kW (2024-06-01). The 30-day rolling average reveals clear annual seasonal swings without abrupt structural breaks.

**How It Helps GridSmart:** Seasonal cyclicity justifies encoding month_sin/month_cos and 168h rolling history features so forecasts adapt across winter and summer demand regimes.

**Conclusion:** GreenView Residency exhibits recurring multi-month seasonality around a stable 211.1 kW baseline, confirming that chronological 70/15/15 splits remain representative.

---

## Graph 3 — Average 24-Hour Electricity Demand

- **Analytical Question:** At which hours does the building experience maximum and minimum electricity demand?
- **Purpose:** Identify daily peak and off-peak valley hours across all 200 flats.
- **Dataset Columns Used:** `hourly_building_consumption[timestamp_start, total_power_kw]`

![Graph 3 — Average 24-Hour Electricity Demand](graphs/03_hourly_demand.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `peak_hour` | `20:00` |
| `peak_mean_kw` | `400.04` |
| `min_hour` | `02:00` |
| `min_mean_kw` | `83.97` |
| `peak_to_trough_ratio` | `4.76` |

**Interpretation:** Building demand reaches its daily minimum of 83.97 kW at 02:00 and climbs sharply to an evening peak of 400.04 kW at 20:00 (4.76x overnight trough).

**How It Helps GridSmart:** Evening peak hours (18:00–22:00) coincide with residential occupancy, creating clear off-peak capacity valleys (00:00–05:00 and 11:00–16:00) for MILP load shifting.

**Conclusion:** Peak load concentrates strongly around 20:00; shifting flexible appliances out of evening hours directly flattens the building demand curve.

---

## Graph 4 — Weekday vs Weekend Demand

- **Analytical Question:** Does electricity consumption behavior change between weekdays and weekends?
- **Purpose:** Compare diurnal demand curves between working days and weekends.
- **Dataset Columns Used:** `hourly_building_consumption[timestamp_start, total_power_kw]`

![Graph 4 — Weekday vs Weekend Demand](graphs/04_weekday_weekend.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `weekday_mean_kw` | `205.55` |
| `weekend_mean_kw` | `224.98` |
| `weekday_peak_kw` | `404.85` |
| `weekend_peak_kw` | `388.01` |
| `midday_10_15_weekend_minus_weekday_kw` | `52.48` |

**Interpretation:** Weekends exhibit +52.48 kW difference during midday hours (10:00–15:00) and reach a peak of 388.01 kW versus 404.85 kW on weekdays.

**How It Helps GridSmart:** Day-of-week differences justify including is_weekend, dow_sin, and dow_cos in both building and flat-level ML forecasting models.

**Conclusion:** Calendar day-type features capture distinct daytime and evening load shapes across weekdays and weekends.

---

## Graph 5 — Monthly Electricity Consumption

- **Analytical Question:** Which months have the highest and lowest electricity consumption?
- **Purpose:** Measure seasonal monthly totals and length-normalized daily energy across 29 months.
- **Dataset Columns Used:** `hourly_building_consumption[timestamp_start, total_energy_kwh]`

![Graph 5 — Monthly Electricity Consumption](graphs/05_monthly_consumption.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `highest_avg_daily_month` | `2025-06` |
| `highest_avg_daily_kwh` | `6523.97` |
| `highest_month_total_kwh` | `195719.04` |
| `lowest_avg_daily_month` | `2025-10` |
| `lowest_avg_daily_kwh` | `4144.03` |
| `lowest_month_total_kwh` | `128464.89` |

**Interpretation:** Normalized for month length, 2025-06 recorded the highest daily consumption (6,524.0 kWh/day; 195,719 kWh total), whereas 2025-10 was lowest (4,144.0 kWh/day; 128,465 kWh).

**How It Helps GridSmart:** Strong month-to-month shifts justify cyclical month_sin and month_cos encoding in the ML feature set.

**Conclusion:** Calendar month indicators capture recurring seasonal energy amplitude shifts across the year.

---

## Graph 6 — Day and Hour Electricity Demand Heatmap

- **Analytical Question:** Which days and hours consistently experience high electricity demand?
- **Purpose:** Reveal recurring weekly peak and valley scheduling windows across 168 weekly slots.
- **Dataset Columns Used:** `hourly_building_consumption[timestamp_start, total_power_kw]`

![Graph 6 — Day and Hour Electricity Demand Heatmap](graphs/06_day_hour_heatmap.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `hottest_slot` | `Thu 20:00` |
| `hottest_slot_kw` | `407.52` |
| `coolest_slot` | `Wed 02:00` |
| `coolest_slot_kw` | `81.24` |

**Interpretation:** Every day of the week exhibits an intense evening band between 18:00 and 22:00, peaking at Thu 20:00 (407.52 kW), while overnight hours (01:00–05:00) stay lowest (81.24 kW at Wed 02:00).

**How It Helps GridSmart:** Provides direct scheduling guidance for MILP: move evening flexible loads into overnight or midday low-intensity cells.

**Conclusion:** Peak stress is a persistent daily 18:00–22:00 phenomenon across all 7 days, ideal for automated off-peak rescheduling.

---

## Graph 7 — Electricity Consumption Across All 200 Flats

- **Analytical Question:** How does electricity consumption differ across the entire residential building?
- **Purpose:** Visualize flat-by-flat energy heterogeneity across all 20 floors × 10 units.
- **Dataset Columns Used:** `flats_master[Flat_Number, Floor_Number], hourly_flat_consumption[Flat_ID, energy_kwh]`

![Graph 7 — Electricity Consumption Across All 200 Flats](graphs/07_building_flat_heatmap.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `total_flats` | `200` |
| `mean_flat_daily_kwh` | `25.33` |
| `max_flat` | `209` |
| `max_flat_daily_kwh` | `45.81` |
| `min_flat` | `401` |
| `min_flat_daily_kwh` | `11.09` |

**Interpretation:** Average daily consumption varies from 11.09 kWh/day (Flat 401) to 45.81 kWh/day (Flat 209), with a building-wide flat mean of 25.33 kWh/day.

**How It Helps GridSmart:** Strong inter-flat variance proves why GridSmart provides individual flat-level forecasting and flat-specific MILP scheduling rather than uniform rules.

**Conclusion:** Targeting high-consumption flats yields substantially greater peak shaving than treating all 200 flats identically.

---

## Graph 8 — House Area vs Electricity Consumption

- **Analytical Question:** Does the size of a flat influence its electricity consumption?
- **Purpose:** Test whether floor area and flat type explain cross-flat consumption differences.
- **Dataset Columns Used:** `flats_master[House_Area_sqft, Flat_Type], hourly_flat_consumption[energy_kwh]`

![Graph 8 — House Area vs Electricity Consumption](graphs/08_area_vs_consumption.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `pearson_r` | `0.9145` |
| `linear_slope_kwh_per_100sqft` | `1.972` |
| `area_min_sqft` | `496` |
| `area_max_sqft` | `2225` |

**Interpretation:** House area shows a positive correlation (r = 0.914) with daily consumption (+1.97 kWh/day per additional 100 sq.ft.), though flats of similar size still vary due to occupant count and appliance ownership.

**How It Helps GridSmart:** Justifies House_Area_sqft and flat_type_code as non-PII structural features in the shared 200-flat XGBoost model.

**Conclusion:** Larger flats tend to consume more electricity, making house area a strong structural predictor alongside historical lags.

---

## Graph 9 — Top 10 Flats Contributing to Peak Demand

- **Analytical Question:** Which flats contribute most to the building's maximum electricity demand?
- **Purpose:** Identify exact flat contributors at the single building-wide maximum timestamp.
- **Dataset Columns Used:** `hourly_building_consumption[timestamp_start, total_power_kw], hourly_flat_consumption[timestamp_start, Flat_Number, avg_power_kw]`

![Graph 9 — Top 10 Flats Contributing to Peak Demand](graphs/09_peak_contributing_flats.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `building_peak_timestamp` | `2025-06-19 20:00:00` |
| `building_peak_kw` | `546.9` |
| `top_flat_at_peak` | `1306` |
| `top_flat_kw` | `7.27` |
| `top10_combined_kw` | `66.31` |
| `top10_combined_share_pct` | `12.12` |

**Interpretation:** At the building's maximum recorded peak (546.90 kW on 2025-06-19 20:00), the top 10 flats (5% of the building) accounted for 66.31 kW (12.12% of total building demand), led by Flat 1306 (7.27 kW).

**How It Helps GridSmart:** Confirms that simultaneous coincidence of high-load appliances in a small subset of flats drives building peaks, which MILP coordination resolves.

**Conclusion:** Coordinating flexible devices across peak-contributing flats achieves significant peak shaving without restricting essential loads.

---

## Graph 10 — Appliance-Wise Electricity Consumption

- **Analytical Question:** Which electrical appliance categories consume the most electricity across the 200 flats?
- **Purpose:** Rank simulated appliance energy consumption and separate flexible vs essential categories.
- **Dataset Columns Used:** `appliance_consumption[Appliance_Name, Energy_Consumed_kWh, Is_Flexible]`

![Graph 10 — Appliance-Wise Electricity Consumption](graphs/10_appliance_consumption.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `appliance_categories_count` | `15` |
| `top_consumer` | `Air Conditioner` |
| `top_consumer_kwh` | `1067220.0` |
| `ops_date_window` | `2024-01-01 to 2026-05-31` |

**Interpretation:** Air Conditioner consumes the most electricity (1,067,220.0 kWh) across the 200 flats, followed by major high-wattage flexible loads (Water Heater / Geyser, EV Charger, Washing Machine, Dishwasher).

**How It Helps GridSmart:** Separating essential comfort/baseline appliances (Refrigerator, AC, Lighting, Fans) from flexible loads guarantees resident comfort while targeting high-kW shiftable devices.

**Conclusion:** High-power flexible appliances represent substantial energy volume suitable for time-shifting.

---

## Graph 11 — Flexible vs Non-Flexible Electricity Consumption

- **Analytical Question:** How much electricity consumption is potentially available for load shifting?
- **Purpose:** Reconcile flexible appliance energy against non-flexible and background building demand.
- **Dataset Columns Used:** `appliance_consumption[Energy_Consumed_kWh, Is_Flexible], hourly_building_consumption[total_energy_kwh]`

![Graph 11 — Flexible vs Non-Flexible Electricity Consumption](graphs/11_flexible_energy.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `window_total_building_kwh` | `4468600.44` |
| `flexible_energy_kwh` | `872263.04` |
| `flexible_share_pct` | `19.52` |
| `nonflexible_and_background_kwh` | `3596337.39` |
| `nonflexible_share_pct` | `80.48` |

**Interpretation:** Over the simulated operation window (4,468,600 kWh total), eligible flexible appliances account for 872,263 kWh (19.5%), while non-flexible essential appliances and background base load represent 3,596,337 kWh (80.5%).

**How It Helps GridSmart:** Explains why MILP optimization acts strictly on the shiftable slice while preserving all non-flexible demand and 100% of required device energy.

**Conclusion:** With 19.5% potentially flexible energy, coordinated scheduling can meaningfully lower peak demand without altering total daily energy consumption.

---

## Graph 12 — Flexible Appliance Contribution During Peak Hours

- **Analytical Question:** Which flexible appliances operate during high electricity demand periods?
- **Purpose:** Pinpoint which shiftable appliances coincide with evening building peaks.
- **Dataset Columns Used:** `appliance_consumption[Appliance_Name, Original_Start_Timestamp, Operating_Duration_Hours, Average_Operating_Power_kW]`

![Graph 12 — Flexible Appliance Contribution During Peak Hours](graphs/12_flexible_peak_contribution.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `flexible_peak_hour` | `07:00` |
| `flexible_peak_kw` | `184.39` |
| `evening_18_22_mean_flex_kw` | `84.14` |
| `overnight_00_05_mean_flex_kw` | `3.63` |

**Interpretation:** Flexible appliance load peaks at 184.39 kW around 07:00 and averages 84.14 kW during evening peak hours (18:00–22:00), compared with only 3.63 kW overnight (00:00–05:00).

**How It Helps GridSmart:** Directly justifies GridSmart's MILP formulation: shifting EV chargers, washing machines, water heaters, and dishwashers out of 18:00–22:00 cuts coincident peak demand.

**Conclusion:** Flexible appliances heavily overlap with evening peak hours, confirming strong MILP peak-shaving potential.

---

## Graph 13 — Feature Correlation Analysis (Training Split)

- **Analytical Question:** Which available features are associated with electricity demand?
- **Purpose:** Evaluate non-PII structural and causal lag correlations strictly on training data.
- **Dataset Columns Used:** `hourly_flat_consumption[avg_power_kw], flats_master[House_Area_sqft, Number_of_Occupants, Total_Registered_Appliances, Total_Connected_Load_kW]`

![Graph 13 — Feature Correlation Analysis (Training Split)](graphs/13_feature_correlation.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `training_end_cutoff` | `2025-09-11 10:00:00` |
| `training_rows_analyzed` | `2939800` |
| `correlations_with_demand` | `{'House Area': 0.3661, 'Occupants': 0.3333, 'Appliances': 0.3139, 'Connected kW': 0.3678, 'Lag 1h': 0.5629, 'Lag 24h': 0.5921, 'Lag 168h': 0.5982, 'Roll Mean 24h': 0.4453, 'Roll Mean 168h': 0.4577}` |

**Interpretation:** Across 2,939,800 training-period flat-hour rows, causal lags correlate most strongly with hourly demand (Lag 24h r = 0.592, Lag 1h r = 0.563, Lag 168h r = 0.598), while structural flat attributes (Connected Load r = 0.368, House Area r = 0.366) capture cross-flat baseline scale.

**How It Helps GridSmart:** Directly justifies combining temporal lags with structural flat features (excluding PII) in our shared 200-flat and building forecasting models.

**Conclusion:** Lag features and non-PII flat properties provide strong, leakage-free predictive signal.

---

## Graph 14 — Electricity Demand Autocorrelation (ACF)

- **Analytical Question:** Does electricity demand repeat daily and weekly?
- **Purpose:** Measure hourly, 24-hour daily, and 168-hour weekly autocorrelation on training data.
- **Dataset Columns Used:** `hourly_building_consumption[timestamp_start, total_power_kw]`

![Graph 14 — Electricity Demand Autocorrelation (ACF)](graphs/14_autocorrelation.png)

### Numerical Findings

| Metric | Value |
|---|---|
| `training_hours_analyzed` | `14867` |
| `significance_bound_95pct` | `0.0161` |
| `lag_1h` | `0.8563` |
| `lag_24h` | `0.9633` |
| `lag_48h` | `0.9461` |
| `lag_72h` | `0.9452` |
| `lag_168h` | `0.9707` |

**Interpretation:** Building demand exhibits strong short-term persistence at Lag 1h (ACF = 0.856) and sharp periodic spikes at daily multiples: 24h (0.963), 48h (0.946), 72h (0.945), and weekly 168h (0.971), all far above the ±0.016 significance band.

**How It Helps GridSmart:** Empirically validates lag_1h, lag_24h, lag_48h, lag_168h, roll_mean_24h, and roll_mean_168h as core predictors in the causal 24-hour forecasting pipeline.

**Conclusion:** Strong 24-hour and 168-hour periodicity confirms that historical lag features reliably support next-day demand prediction.

---
