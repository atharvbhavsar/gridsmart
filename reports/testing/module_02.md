# Independent QA Report — Module 02: Raw Data Acquisition and Ingestion

- **Module Name:** Module 02 — Raw Data Acquisition and Ingestion
- **Date:** 2026-12-06
- **Official Source:** `https://archive.ics.uci.edu/dataset/321/electricityloaddiagrams20112014` (`https://archive.ics.uci.edu/api/dataset?id=321`, archive `https://archive.ics.uci.edu/static/public/321/electricityloaddiagrams20112014.zip`, DOI `10.24432/C58C86`)
- **Final Module Status:** **PASS**

---

## 1. Requirements & Independent QA Checklist Verified

| QA Check | Requirement | Independent Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Correct official dataset source | Verified `configs/ingestion.yaml`, `data/raw/manifest.json`, and UCI API `id=321` match (`archive_url`, `uci_id=321`, `doi=10.24432/C58C86`) | PASS |
| QA-02 | File download and local-file ingestion | Verified live download (`scripts/download_dataset.py`), local archive ingestion (`scripts/ingest_dataset.py` Run 1 & 2), and local HTTP server fixtures (`test_downloader.py`) | PASS |
| QA-03 | Valid and corrupted archives | Valid ZIP extracted cleanly; plain non-ZIP and CRC/payload-corrupted ZIP archives rejected with `ArchiveExtractionError` (`test_downloader.py`) | PASS |
| QA-04 | Safe archive extraction | Verified Zip Slip (`../`, `/abs/`, `C:`), symlink (`0o120777`), and zip-bomb (`max_uncompressed_bytes`) rejections (`test_downloader.py`) | PASS |
| QA-05 | Missing files | Verified `FileNotFoundError` in `RawDatasetParser`, `ChecksumVerificationError` in `verify_sha256`, and `ArchiveExtractionError` when `LD2011_2014.txt` is absent from ZIP | PASS |
| QA-06 | Interrupted downloads | Verified `Content-Length` truncation cleans up `.part` staging file and raises `DownloadError` after retries, plus HTTP 503 & timeout retries (`test_downloader.py`) | PASS |
| QA-07 | Incorrect delimiters | Verified comma-delimited and tab-delimited files raise `MalformedRecordError` (`test_parser.py`) | PASS |
| QA-08 | Decimal notation conversion | Verified `,` → `.` conversion on real data and fixtures, rejection of `.` when `,` configured, and support for `.` decimal config with rejection of `,` (`test_parser.py`) | PASS |
| QA-09 | Malformed rows & timestamp parsing | Verified wrong column counts, invalid timestamps, non-numeric, empty, `NaN`, and wrong-decimal rows in both `strict=True` and `strict=False` modes (`test_parser.py`) | PASS |
| QA-10 | Duplicate ingestion attempts | Verified `scripts/ingest_dataset.py` Run 2 skips download & extraction (`downloaded=false, extracted=false`) and `test_run_ingestion_is_idempotent_and_populates_manifest` creates zero duplicate files or manifest entries | PASS |
| QA-11 | Checksum consistency & unmodified raw data | Streamed `LD2011_2014.txt` directly out of `electricityloaddiagrams20112014.zip` and confirmed byte-for-byte SHA-256 equality (`d51565f2cb5a6b768d06ba1bbd3c084c6e2f3aab07f00c6f2dcb80e90175124b`) with disk file | PASS |
| QA-12 | Metadata completeness | Verified `data/raw/manifest.json` contains source, DOI, retrieval timestamp, documentation (format, delimiter, decimal, timezone, unit, kWh divisor, DST, missing/zero notes), file sizes, SHA-256s, and `parsed_summary` | PASS |
| QA-13 | Large-file handling | Streamed `710,998,915` byte (`~678 MiB`) `LD2011_2014.txt` (`52,034,976` measurement cells across `140,256` rows) cleanly in ~45s per pass using `chunk_size_rows=10000` | PASS |

---

## 2. Direct Raw-vs-Parsed Record Comparison

Selected rows across `data/raw/LD2011_2014.txt` (start, March DST day, October DST day, mid-2013 active load, final row) were parsed via `RawDatasetParser.iter_chunks` and compared across all 370 customer columns directly against the raw semicolon-delimited file lines:

| Timestamp | Sampled Raw vs Parsed Values (`MT_001`, `MT_100`, `MT_370`) | All 370 Columns Match |
| :--- | :--- | :--- |
| `2011-01-01 00:15:00` | `0.0`, `0.0`, `0.0` | Exact match |
| `2011-03-27 01:15:00` (March DST) | `0.0`, `0.0`, `0.0` | Exact match |
| `2011-10-30 01:15:00` (October DST) | `0.0`, `0.0`, `0.0` | Exact match |
| `2013-07-15 14:00:00` | `1.26903553299492`, `257.656458055925`, `19264.8648648649` | Exact match |
| `2015-01-01 00:00:00` | `2.53807106598985`, `9.32090545938748`, `7135.13513513513` | Exact match |

---

## 3. Record & Artifact Reconciliation

- **Archive (`electricityloaddiagrams20112014.zip`):** `261,335,609` bytes, SHA-256 `f6c4d0e0df12ecdb9ea008dd6eef3518adb52c559d04a9bac2e1b81dcfc8d4e1`
- **Extracted Raw File (`LD2011_2014.txt`):** `710,998,915` bytes, SHA-256 `d51565f2cb5a6b768d06ba1bbd3c084c6e2f3aab07f00c6f2dcb80e90175124b` (matches ZIP member stream byte-for-byte)
- **AppleDouble Archive Entry (`__MACOSX/._LD2011_2014.txt`):** `1,080` bytes, SHA-256 `9539997fea830a04f1d74ae4272d81d735fc43b773d92251e7260de9b67ffeaf`
- **Total Data Records Encountered (`total_record_count`):** `140,256`
- **Parsed Valid Records (`row_count`):** `140,256`
- **Rejected Malformed Records (`malformed_record_count`):** `0`
- **Reconciliation Check:** `140,256 (parsed) + 0 (rejected) = 140,256 (total)` — exact match with UCI metadata (`140,256` rows, `370` customers `MT_001`–`MT_370`, `371` total columns).

---

## 4. Defects Identified and Fixes Applied During QA

| Defect ID | Severity | Description | Fix Applied |
| :--- | :--- | :--- | :--- |
| QA-M02-01 | Medium | `safe_extract_zip` in `src/gridsmart/ingestion/downloader.py` did not catch `zipfile.BadZipFile`, `zlib.error`, `EOFError`, `RuntimeError`, or `OSError` when reading a CRC-corrupted or truncated ZIP member stream, allowing raw exceptions to escape instead of `ArchiveExtractionError`. | Wrapped ZIP opening and streaming extraction in `try ... except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, OSError)` raising `ArchiveExtractionError`; verified with corrupted-CRC ZIP test in `tests/unit/test_downloader.py`. |
| QA-M02-02 | Low | `ParseReport` and `ParsedDatasetSummary` lacked an explicit `total_record_count` (`row_count + malformed_record_count`) field for parsed/rejected/total reconciliation. | Added `ParseReport.total_record_count` property, `ParsedDatasetSummary.total_record_count` field, and logging in `parser.py` and `scripts/ingest_dataset.py`; verified in `tests/unit/test_parser.py` and real `manifest.json`. |
| QA-M02-03 | Low | Unit tests lacked explicit coverage for symlink ZIP entries, missing raw files in parser/checksum verifier, missing expected file inside ZIP, incorrect delimiters (`,` and `\t`), and `.` decimal separator mode. | Added unit tests covering all 6 scenarios across `tests/unit/test_downloader.py` and `tests/unit/test_parser.py` (total unit suite expanded from 97 to 103 tests). |

---

## 5. Test Execution Commands & Observed Results

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
uv run python scripts/ingest_dataset.py
```

- `uv run ruff check .` → `All checks passed!`
- `uv run ruff format --check .` → `34 files already formatted`
- `uv run pytest -m unit -v` → `103 passed, 1 deselected in 17.18s`
- `uv run python scripts/ingest_dataset.py` (Run 1 & Run 2) → `RUN1=0`, `RUN2=0`, `total_record_count=140256`, `row_count=140256`, `malformed_record_count=0`, Run 2 skipped download and extraction (`downloaded=false`, `extracted=false`).

---

## 6. Remaining Limitations

1. Raw files in `data/raw/` and `logs/ingestion.jsonl` remain untracked in Git per security and storage rules.
2. Live PostgreSQL integration testing from Module 01 remains independent of Module 02 ingestion (no database writes are part of Module 02).
