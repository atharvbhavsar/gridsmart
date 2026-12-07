# Data Transformation Report — Module 05

- **Generated (UTC):** 2026-12-06T13:26:34.032460+00:00
- **Dataset ID:** `uci_eld_2012_2014_community_v1`
- **Scope Note:** Selected customer aggregate represents a **simulated community**, not a single physical building.
- **Timestamp Convention:** `interval_start_left_closed_left` (15-min end-of-interval shifted by `-15 min`, floored to hour start).
- **Units:** Average Power (`kW`), Energy (`kWh`).

## 1. Transformation Summary

- **15-minute intervals ingested:** `105,216`
- **Hourly records exported:** `26,304` (`2012-01-01 00:00:00` to `2014-12-31 23:00:00`)
- **Incomplete hours detected:** `0` (policy: `flag_and_preserve`)
- **Consistent customer count:** `311` (hash: `88d6a3172b19533e...`)
- **Total community energy:** `5,340,783,622.19 kWh`
- **15-min vs hourly kWh conservation diff:** `0.000000000 kWh`
- **Mean hourly average power:** `203,040.74 kW`
- **Max hourly average power:** `445,669.66 kW`
- **Max 15-min community peak:** `448,788.54 kW`

## 2. Exported Artifacts

- `data/processed/community_load_hourly.parquet` (SHA-256 `a654da7a503b6a43908f55a3e36d0c578e370e40387d8dc3b0623562b3641383`)
- `data/processed/community_load_hourly.csv` (SHA-256 `d94d47e45294b2ac0c784f8b07efdfed28998193f2b7dab507771b4fe885c655`)
- `data/processed/community_customers.parquet` & `data/processed/community_customers.csv`
