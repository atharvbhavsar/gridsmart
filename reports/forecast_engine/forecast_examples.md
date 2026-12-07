# Module 09 — 24-Hour Historical Replay Forecast Examples

> [!NOTE]
> All outputs below were executed using `execution_mode = "historical_replay"` against archived `data/processed/community_load_hourly.parquet` records strictly prior to each `forecast_origin`. Historical replay is used strictly for offline/demonstration verification and does **not** represent live electricity metering.

## Approved Model & Strategy

- **Approved Model Version**: `xgb_lr05_d4_n400_sub85_l1` (`xgboost`, recursive 24-hour rollout)
- **Feature Schema Version**: `1.0.0` (`max_lookback_hours = 168`)
- **Dataset ID**: `uci_eld_2012_2014_community_v1`
- **Uncertainty Method**: `not_included_no_validated_intervals` (confidence bounds intentionally omitted `null` until calibrated conformal/quantile bounds are validated)

## Example 1 — Test Split Start (`2014-07-22 00:00:00`)

- **Command**:
  ```powershell
  uv run python scripts/run_forecast.py --origin "2014-07-22 00:00:00" --output-json reports/forecast_engine/example_forecast_2014_07_22.json
  ```
- **Run ID**: `8e8af853-7fc9-566d-b151-9f2c5ed2d5f1`
- **History Window Used**: `2014-07-15T00:00:00` to `2014-07-21T23:00:00` (`168` consecutive hours)
- **Summary Peak Load**: `365,774.41 kW`
- **Summary 24h Energy**: `6,008,940.52 kWh`
- **Output File**: `reports/forecast_engine/example_forecast_2014_07_22.json`

## Example 2 — Holiday / Winter Origin (`2014-12-25 00:00:00`)

- **Command**:
  ```powershell
  uv run python scripts/run_forecast.py --origin "2014-12-25 00:00:00" --output-json reports/forecast_engine/example_forecast_2014_12_25.json
  ```
- **Run ID**: `4475124a-1978-5610-ac0a-a1da4e20458c`
- **History Window Used**: `2014-12-18T00:00:00` to `2014-12-24T23:00:00` (`168` consecutive hours)
- **Summary Peak Load**: `227,244.39 kW`
- **Summary 24h Energy**: `4,149,691.80 kWh`
- **Output File**: `reports/forecast_engine/example_forecast_2014_12_25.json`
