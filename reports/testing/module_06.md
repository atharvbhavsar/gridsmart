# Independent QA Report — Module 06: Feature Engineering (24h-Aligned Chronological Splits)

- **Module Name:** Module 06 — Feature Engineering
- **Date:** 2026-12-06
- **Source Hourly Dataset:** `data/processed/community_load_hourly.parquet` (`26,304` rows)
- **Final Module Status:** **PASS**

---

## 1. Independent QA Checklist Verified

| QA Check | Requirement | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Chronological 70/15/15 split aligned to complete 24-hour windows | `train`: `18,312` rows (`763` x 24h, `70.06%`), `validation`: `3,912` rows (`163` x 24h, `14.97%`), `test`: `3,912` rows (`163` x 24h, `14.97%`) | PASS |
| QA-02 | Exact split boundaries & record counts persisted | Saved in `reports/features/feature_engineering_report.json` and `.md` (`is_multiple_of_24h=true`, `complete_24h_windows`, `start_timestamp`, `end_timestamp`) | PASS |
| QA-03 | Complete 24-hour evaluation windows inside respective partitions | Every split starts at `00:00:00`, ends at `23:00:00`, and `row_count % 24 == 0` (`test_24h_partition_alignment_and_cross_partition_historical_lags` & real Parquet check) | PASS |
| QA-04 | Historical lag values from earlier partitions allowed at forecast origin | Verified `validation` row 0 `lag_1h` = `train` final row, and `test` row 0 `lag_1h` = `validation` final row (`REAL_24H_BOUNDARIES_AND_CROSS_PARTITION_LAGS_OK`) | PASS |
| QA-05 | Lag 1, 24, 168 & shifted rolling mean/std/min/max math | Verified on controlled known series (`test_features_qa.py`) & real splits (`< 1e-8`) | PASS |
| QA-06 | Timestamp gaps do not misalign lags | Verified missing hour leaves missing lag as `NaN` rather than shifting (`test_features_qa.py`) | PASS |
| QA-07 | Calendar & cyclical features | Verified `hour_of_day`, `day_of_week`, `month`, `is_weekend`, `[-1, 1]` bounds | PASS |
| QA-08 | Zero future-data leakage across cleaning, features, and preprocessing | Mutating post-cutoff values leaves earlier features bit-for-bit unchanged; `training_feature_stats` fitted strictly on `train` (`< 1e-8`) | PASS |
| QA-09 | Held-out test dataset isolated from model selection & fitting | Marked `held_out_for_final_evaluation_only=true`; mutating held-out test values leaves `train`, `validation`, `feature_names`, and `training_feature_stats` unchanged | PASS |
| QA-10 | Feature schema & training-inference parity | Verified all column names and dtypes (`int32`, `float64`) match `feature_schema.json`, and `build_inference_feature_row` matches offline `test_df` row | PASS |

---

## 2. Exact Split Boundaries & Record Counts (Real Dataset)

| Split | Rows | Complete 24h Windows | Start Timestamp | End Timestamp | Mean Target (kW) | Held-Out Only |
| :--- | ---: | ---: | :--- | :--- | ---: | :--- |
| `train` | `18,312` | `763` | `2012-01-08 00:00:00` | `2014-02-08 23:00:00` | `204,213.27` | `false` |
| `validation` | `3,912` | `163` | `2014-02-09 00:00:00` | `2014-07-21 23:00:00` | `191,666.46` | `false` |
| `test` | `3,912` | `163` | `2014-07-22 00:00:00` | `2014-12-31 23:00:00` | `209,878.12` | `true` |

---

## 3. Execution Commands & Observed Results

```powershell
uv run python scripts/build_features.py
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
```

- `uv run python scripts/build_features.py` → `BUILD_EXIT=0` (`18,312` / `3,912` / `3,912` rows, `27` features)
- `uv run ruff check .` → `All checks passed!`
- `uv run ruff format --check .` → `79 files already formatted`
- `uv run pytest -m unit -v` → **`145 passed, 2 deselected in 27.46s`** (0 warnings)
- Real boundary & cross-partition lag check → `REAL_24H_BOUNDARIES_AND_CROSS_PARTITION_LAGS_OK`
