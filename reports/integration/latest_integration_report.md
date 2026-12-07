# GridSmart End-to-End Integration Report (`onl-a7812f42-52be-4f5d-bd21-cd008dbdc688`)

- **Overall Status:** `completed`
- **Contract Version:** `1.0.0`
- **Dataset ID:** `uci_eld_2012_2014_community_v1`
- **Model Version:** `xgb_lr05_d4_n400_sub85_l1` (`xgboost`, `recursive`)
- **Forecast Run ID:** `373f3f24-2d6c-5e7e-afd8-2651ad906d1d` (origin: `2014-08-26 00:00:00`)
- **Peak Analysis ID:** `4ed63a0b-9cf6-56f9-aaf4-74f0aa038e13` (overall risk: `overload`)
- **Scenario ID:** `c063eefd-9a25-50e4-a4b0-acef530b5ff6` (`medium`, devices=60)
- **Optimization ID:** `9db08b93-584a-5eba-a817-63ddc5b4a343` (solver=`HiGHS`, status=`optimal`, valid=`True`)

## Headline Metrics

- Predicted 24h Peak: `368,349.94 kW` (24h energy: `6,073,528.38 kWh`)
- Load Factor: `0.6870`
- Original Total Peak (with flexible devices): `370,690.82 kW`
- MILP Optimized Peak: `368,349.94 kW` (reduction `2,340.88 kW` / `0.63%`)
- Energy Conservation Preserved: `True`

## Executed Stages

| Stage | Status | Attempts | Duration (s) |
| :--- | :--- | ---: | ---: |
| `validate_compatibility` | `completed` | 1 | 0.1024 |
| `fetch_history_and_forecast` | `completed` | 1 | 0.1187 |
| `detect_peaks` | `completed` | 1 | 0.0068 |
| `prepare_flexible_scenario` | `completed` | 1 | 0.0262 |
| `optimize_and_validate` | `completed` | 1 | 0.0689 |
| `persist_reports` | `completed` | 1 | 0.0000 |
