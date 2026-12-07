# Before-and-After Data Quality Report — Module 04

- **Generated (UTC):** 2026-12-07T16:54:37.978737+00:00
- **Analysis Window:** `2012-01-01 00:15:00` to `2026-05-31 23:45:00`
- **Training Cutoff for Threshold Fitting:** `<= 2022-01-01 00:00:00`

## 1. Before vs After Cleaning Metrics

| Metric | Before Cleaning (Target Window) | After Cleaning |
| :--- | ---: | ---: |
| Row count | 505,380 | 505,439 |
| Customer columns | 311 | 311 |
| Missing timestamps | 59 | 0 |
| Duplicate timestamps | 0 | 0 |
| Missing values (NaN) | 660 | 0 |
| Negative values | 84 | 0 |
| Infinite values | 0 | 0 |
| Zero values | 44,347 | 41,957 |
| Aggregate mean load (kW) | 211,619.04 | 211,622.36 |
| Aggregate peak load (kW) | 592,102.26 | 592,102.26 |

## 2. Record & Cell Reconciliation

- **Raw rows total:** `540,468`
- **Pre-window rows excluded (`< 2012-01-01 00:15:00`):** `35,040`
- **Post-window rows excluded (`> 2026-05-31 23:45:00`):** `0`
- **Invalid timestamp rows quarantined:** `0`
- **Duplicate rows removed:** `48`
- **Unimputable rows quarantined:** `0`
- **Reindexed missing timestamp rows added:** `59`
- **Final accepted rows:** `505,439`
- **Raw customers total:** `370` (`311` selected + `59` excluded)
- **Corrected cells:** `25,204` (`21,484` causally imputed, `6,111` DST-adjusted)
- **Suspicious spike cells flagged (peaks preserved):** `3,704`

## 3. Operations Breakdown

| Operation Type | Count |
| :--- | ---: |
| `dst_october_halve_aggregated` | 12 |
| `imputed_causal_ffill_lag_1` | 19,361 |
| `imputed_causal_ffill_lag_2` | 617 |
| `imputed_causal_ffill_lag_3` | 617 |
| `imputed_causal_ffill_lag_4` | 617 |
| `imputed_causal_seasonal_lag_672` | 272 |
| `suspicious_spike_flagged` | 3,704 |
