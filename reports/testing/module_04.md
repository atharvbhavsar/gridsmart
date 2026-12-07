# Independent QA Report — Module 04: Data Cleaning and Quality Validation

- **Module Name:** Module 04 — Data Cleaning and Quality Validation
- **Date:** 2026-12-06
- **Source Dataset:** `data/raw/LD2011_2014.txt` (SHA-256 `d51565f2cb5a6b768d06ba1bbd3c084c6e2f3aab07f00c6f2dcb80e90175124b`, confirmed unmodified)
- **Final Module Status:** **PASS**

---

## 1. Independent QA Checklist Verified

| QA Check | Requirement | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Missing values & consecutive missing readings | Tested single/consecutive NaNs: gaps `<= max_causal_ffill_steps` use causal ffill; gaps `> max_causal_ffill_steps` fall back strictly to past `seasonal_lag_steps` / `fallback_daily_lag_steps`, or quarantine if unimputable (`test_cleaning_qa.py`) | PASS |
| QA-02 | Missing timestamps | Tested reindexing missing 15-min gaps + causal imputation (`test_cleaning.py`, `test_cleaning_qa.py`) | PASS |
| QA-03 | Duplicate records & conflicting duplicate values | Tested conflicting values `(20.0 vs 30.0 / 99.0)` under `keep_first`, `mean`, and `reject_all`; verified exact `duplicate_rows_removed` reconciliation & `rejected_df` entries | PASS |
| QA-04 | Negative and infinite values | Tested `-5.0`, `-10.0`, `+inf`, `-inf` causal imputation & `operations_df` logging (`original_value`, `cleaned_value`, `is_imputed=True`) | PASS |
| QA-05 | Valid zero consumption | Verified valid `0.0` readings outside March DST windows remain `0.0` untouched (`test_cleaning_qa.py`; `5,888` legitimate zeros preserved on real dataset) | PASS |
| QA-06 | Inactive customers | Verified inactive customers (`selected_for_community=False`) are excluded with `excluded_customers_count` reconciled (`test_cleaning_qa.py`; `59` excluded on real dataset) | PASS |
| QA-07 | Legitimate demand peaks vs suspicious spikes | Verified normal peaks (`120.0`, `125.0`) are preserved unflagged while extreme spikes (`5000.0`) are flagged (`audit_suspicious_spike_count == 1`, `is_spike_flagged=True`) and preserved intact (`448,788.54 kW` peak preserved on real dataset) | PASS |
| QA-08 | Unordered timestamps & invalid timestamps | Verified out-of-order rows sorted chronologically (`mergesort`) and unparseable timestamps quarantined (`stage="timestamp_standardization"`) | PASS |
| QA-09 | Daylight-saving-time transitions | Verified March spring-forward zero drop causal imputation (`2,391` cells) and October fall-back `0.5x` de-aggregation (`12` intervals / `3,720` cells) | PASS |
| QA-10 | Future-data leakage test | Altered all values after `t_split` (`> train_end_timestamp`) to `999,999.0`, `NaN`, `-999.0`; verified every cleaned value, audit flag, and `spike_thresholds` in `<= t_split` remained bit-for-bit identical (`test_no_future_data_leakage_across_entire_causal_cleaning_pipeline`) | PASS |
| QA-11 | Imputation flags & rejected-record logs accuracy | Verified `audit_imputed_count`, `audit_dst_adjusted`, `audit_suspicious_spike_count`, `operations_df`, and `rejected_df` against exact expected counts | PASS |
| QA-12 | Pipeline reproducibility (run twice) | Ran `scripts/clean_dataset.py` twice on `LD2011_2014.txt`; all 3 output Parquet files matched SHA-256 bit-for-bit | PASS |
| QA-13 | Record reconciliation & raw checksum preservation | Verified `140,256` raw rows = `35,040` pre-window + `105,216` accepted, `370` raw customers = `311` selected + `59` excluded, `32,722,176` cells = `32,716,065` unchanged + `6,111` corrected; raw SHA-256 preserved | PASS |

---

## 2. Reproducibility Hashes (Real Dataset — Run 1 vs Run 2)

| Output Artifact | Size (bytes) | SHA-256 (Identical Across Run 1 & Run 2) |
| :--- | ---: | :--- |
| `data/interim/cleaned_community_load_15min.parquet` | `36,836,615` | `210aa53698036f766e04b99263642d46fa2be4e745d5793c5df983dd8dfb0f9b` |
| `data/interim/cleaning_operations_log.parquet` | `18,592` | `aee9aa0ad3b0d5a97110fced340af32d90c8342d82f2b7fe408fd4e6e018e2cf` |
| `data/interim/rejected_records.parquet` | `2,737` | `85f0acb9fc645f011d758847570a322b56457cc8524a9696cf516e82fd3156cb` |
| `data/raw/LD2011_2014.txt` (preserved unmodified) | `710,998,915` | `d51565f2cb5a6b768d06ba1bbd3c084c6e2f3aab07f00c6f2dcb80e90175124b` |

---

## 3. Defects Identified & Fixes Applied During QA

| Defect ID | Severity | Description | Fix Applied | Verification After Fix |
| :--- | :--- | :--- | :--- | :--- |
| QA-M04-01 | Medium | In `_causal_impute_value`, mutating `arr` in-place during chronological iteration allowed consecutive forward-fills to chain past `max_causal_ffill_steps` indefinitely rather than falling back to `seasonal_lag_steps` / `fallback_daily_lag_steps`. | Passed `orig_valid_mask` (observed valid cells before imputation) so `causal_ffill_lag_k` only reads originally observed values within `max_causal_ffill_steps`, falling back to causal seasonal/daily lags on longer gaps (`src/gridsmart/processing/cleaner.py`). | `test_consecutive_missing_respects_max_ffill_and_uses_causal_lag_fallback` passed. |
| QA-M04-02 | Medium | Under `duplicate_timestamp_policy="reject_all"`, `reconciliation.duplicate_rows_removed` evaluated `selected_df.index.duplicated()` *after* duplicates had already been removed, reporting `0` instead of `2`. | Captured `duplicate_rows_removed = int(dup_all.sum())` prior to filtering `selected_df` in `src/gridsmart/processing/cleaner.py`. | `test_reject_all_conflicting_duplicates_reconciles_exact_removed_count` passed (`duplicate_rows_removed == 2`). |

---

## 4. Execution Commands & Observed Results

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
uv run python scripts/clean_dataset.py
```

- `uv run ruff check .` → `All checks passed!`
- `uv run ruff format --check .` → `56 files already formatted`
- `uv run pytest -m unit -v` → `126 passed, 1 deselected in 24.35s`
- `uv run python scripts/clean_dataset.py` (twice) → `EXIT=0`, identical SHA-256 across all 3 Parquet outputs, raw SHA-256 unchanged.
