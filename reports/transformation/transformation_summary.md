# Data Transformation Report — Module 05

- **Generated (UTC):** 2026-12-07T16:54:45.087847+00:00
- **Dataset ID:** `uci_eld_2012_2026_extended_v1`
- **Scope Note:** Selected customer aggregate represents a **simulated community**, not a single physical building.
- **Timestamp Convention:** `interval_start_left_closed_left` (15-min end-of-interval shifted by `-15 min`, floored to hour start).
- **Units:** Average Power (`kW`), Energy (`kWh`).

## 1. Transformation Summary

- **15-minute intervals ingested:** `505,439`
- **Hourly records exported:** `126,360` (`2012-01-01 00:00:00` to `2026-05-31 23:00:00`)
- **Incomplete hours detected:** `1` (policy: `flag_and_preserve`)
- **Consistent customer count:** `311` (hash: `88d6a3172b19533e...`)
- **Total community energy:** `26,740,548,470.70 kWh`
- **15-min vs hourly kWh conservation diff:** `0.000000000 kWh`
- **Mean hourly average power:** `211,622.29 kW`
- **Max hourly average power:** `583,577.64 kW`
- **Max 15-min community peak:** `592,102.26 kW`

## 2. Exported Artifacts

- `data/processed/community_load_hourly.parquet` (SHA-256 `994ac45488b19a33deba873a42efb16c577c19da968e1cb48041e7269efc1c11`)
- `data/processed/community_load_hourly.csv` (SHA-256 `f7c18eaab6e50103475ac5d4f634e63550f82b919d577d0ce8b416cf327fbaa9`)
- `data/processed/community_customers.parquet` & `data/processed/community_customers.csv`
