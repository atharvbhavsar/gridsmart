# Before-and-After Data Quality Report — Module 04

- **Generated (UTC):** 2026-12-06T13:20:41.571584+00:00
- **Analysis Window:** `2012-01-01 00:15:00` to `2015-01-01 00:00:00`
- **Training Cutoff for Threshold Fitting:** `<= 2014-01-01 00:00:00`

## 1. Before vs After Cleaning Metrics

| Metric | Before Cleaning (Target Window) | After Cleaning |
| :--- | ---: | ---: |
| Row count | 105,216 | 105,216 |
| Customer columns | 311 | 311 |
| Missing timestamps | 0 | 0 |
| Duplicate timestamps | 0 | 0 |
| Missing values (NaN) | 0 | 0 |
| Negative values | 0 | 0 |
| Infinite values | 0 | 0 |
| Zero values | 8,279 | 5,888 |
| Aggregate mean load (kW) | 203,042.96 | 203,040.74 |
| Aggregate peak load (kW) | 448,788.54 | 448,788.54 |

## 2. Record & Cell Reconciliation

- **Raw rows total:** `140,256`
- **Pre-window rows excluded (`< 2012-01-01 00:15:00`):** `35,040`
- **Post-window rows excluded (`> 2015-01-01 00:00:00`):** `0`
- **Invalid timestamp rows quarantined:** `0`
- **Duplicate rows removed:** `0`
- **Unimputable rows quarantined:** `0`
- **Reindexed missing timestamp rows added:** `0`
- **Final accepted rows:** `105,216`
- **Raw customers total:** `370` (`311` selected + `59` excluded)
- **Corrected cells:** `6,111` (`2,391` causally imputed, `6,111` DST-adjusted)
- **Suspicious spike cells flagged (peaks preserved):** `308`

## 3. Operations Breakdown

| Operation Type | Count |
| :--- | ---: |
| `dst_october_halve_aggregated` | 12 |
| `imputed_causal_ffill_lag_1` | 600 |
| `imputed_causal_ffill_lag_2` | 597 |
| `imputed_causal_ffill_lag_3` | 597 |
| `imputed_causal_ffill_lag_4` | 597 |
| `suspicious_spike_flagged` | 308 |
