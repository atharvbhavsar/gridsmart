"""Task 7: Memory-efficient Excel workbook discovery, validation, and ingestion pipeline."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from gridsmart.exceptions import ConfigurationError, MalformedRecordError
from gridsmart.logging import get_logger

logger = get_logger("ingestion.excel")


@dataclass(frozen=True)
class ExcelWorkbookSummary:
    workbook_name: str
    row_count: int
    customer_count: int
    invalid_timestamp_count: int
    invalid_numeric_cell_count: int
    real_rows: int
    synthetic_rows: int
    sha256_checksum: str


@dataclass(frozen=True)
class ExcelIngestionResult:
    workbooks: list[ExcelWorkbookSummary]
    total_rows: int
    customer_count: int
    total_invalid_timestamps: int
    total_invalid_numeric_cells: int
    combined_parquet_path: Path | None
    manifest_path: Path


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def discover_raw_excel_workbooks(excel_dir: Path = Path("data/raw_excel")) -> list[Path]:
    """Discover yearly GridSmart_Raw_*.xlsx workbooks in chronological order."""
    if not excel_dir.exists():
        raise ConfigurationError(f"Excel dataset directory does not exist: {excel_dir}")
    files = sorted(excel_dir.glob("GridSmart_Raw_*.xlsx"))
    if not files:
        raise ConfigurationError(f"No GridSmart_Raw_*.xlsx workbooks found in {excel_dir}")
    return files


def ingest_raw_excel_dataset(
    excel_dir: Path = Path("data/raw_excel"),
    *,
    output_parquet_path: Path | None = Path("data/interim/raw_excel_ingested.parquet"),
    manifest_path: Path = Path("data/raw_excel/ingestion_manifest.json"),
    force_reingest: bool = False,
) -> tuple[pd.DataFrame, ExcelIngestionResult]:
    """Load, validate, and combine all yearly raw Excel workbooks with provenance preservation."""
    workbooks = discover_raw_excel_workbooks(excel_dir)

    # Duplicate ingestion guard: if manifest matches all SHA-256s and cached parquet exists, reuse
    if (
        not force_reingest
        and manifest_path.exists()
        and output_parquet_path
        and output_parquet_path.exists()
    ):
        try:
            prev = json.loads(manifest_path.read_text(encoding="utf-8"))
            prev_hashes = {
                w["workbook_name"]: w["sha256_checksum"] for w in prev.get("workbooks", [])
            }
            current_hashes = {p.name: _sha256_file(p) for p in workbooks}
            if prev_hashes == current_hashes and len(prev_hashes) == len(workbooks):
                logger.info(
                    "All Excel workbook checksums match previous ingestion; loading cached parquet"
                )
                cached_df = pd.read_parquet(output_parquet_path)
                summaries = [ExcelWorkbookSummary(**w) for w in prev["workbooks"]]
                return cached_df, ExcelIngestionResult(
                    workbooks=summaries,
                    total_rows=int(prev["total_rows"]),
                    customer_count=int(prev["customer_count"]),
                    total_invalid_timestamps=int(prev["total_invalid_timestamps"]),
                    total_invalid_numeric_cells=int(prev["total_invalid_numeric_cells"]),
                    combined_parquet_path=output_parquet_path,
                    manifest_path=manifest_path,
                )
        except Exception as exc:
            logger.warning("Failed to load cached Excel ingestion parquet: %s", exc)

    expected_customers: list[str] | None = None
    frames: list[pd.DataFrame] = []
    summaries: list[ExcelWorkbookSummary] = []

    for wb_path in workbooks:
        try:
            df = pd.read_excel(wb_path, sheet_name="RawLoadData", engine="calamine")
        except Exception as exc:
            raise MalformedRecordError(
                f"Failed to read Excel workbook {wb_path.name}: {exc}"
            ) from exc

        if "Timestamp" not in df.columns or "Data_Source" not in df.columns:
            raise MalformedRecordError(
                f"Workbook {wb_path.name} missing required 'Timestamp' or 'Data_Source' column"
            )

        cust_cols = [c for c in df.columns if c not in ("Timestamp", "Data_Source")]
        if not cust_cols:
            raise MalformedRecordError(f"Workbook {wb_path.name} contains zero customer columns")
        if expected_customers is None:
            expected_customers = cust_cols
        elif cust_cols != expected_customers:
            raise MalformedRecordError(
                f"Customer schema mismatch in {wb_path.name}: "
                f"expected {len(expected_customers)} columns, got {len(cust_cols)}"
            )

        # Parse timestamps safely (supports both '-' and '/' separator variants)
        raw_ts = df["Timestamp"].astype(str).str.strip()
        parsed_ts = pd.to_datetime(raw_ts, format="mixed", errors="coerce")
        invalid_ts_count = int(parsed_ts.isna().sum())
        df["Timestamp"] = parsed_ts

        # Coerce customer columns to float64 while counting invalid string entries
        invalid_num_count = 0
        for col in cust_cols:
            if not pd.api.types.is_numeric_dtype(df[col]):
                raw_non_null = df[col].notna().sum()
                coerced = pd.to_numeric(df[col], errors="coerce")
                invalid_num_count += int(raw_non_null - coerced.notna().sum())
                df[col] = coerced.astype("float64")
            else:
                df[col] = df[col].astype("float64")

        df["Data_Source"] = df["Data_Source"].astype(str).str.strip()
        real_rows = int((df["Data_Source"] == "real_historical").sum())
        synth_rows = int((df["Data_Source"] == "synthetic_generated").sum())

        sha = _sha256_file(wb_path)
        summaries.append(
            ExcelWorkbookSummary(
                workbook_name=wb_path.name,
                row_count=len(df),
                customer_count=len(cust_cols),
                invalid_timestamp_count=invalid_ts_count,
                invalid_numeric_cell_count=invalid_num_count,
                real_rows=real_rows,
                synthetic_rows=synth_rows,
                sha256_checksum=sha,
            )
        )
        frames.append(df)
        logger.info(
            "Ingested Excel workbook",
            extra={
                "workbook": wb_path.name,
                "rows": len(df),
                "invalid_num_cells": invalid_num_count,
            },
        )

    combined = pd.concat(frames, ignore_index=True)
    if output_parquet_path is not None:
        output_parquet_path.parent.mkdir(parents=True, exist_ok=True)
        combined.to_parquet(output_parquet_path, index=False)

    result = ExcelIngestionResult(
        workbooks=summaries,
        total_rows=len(combined),
        customer_count=len(expected_customers or []),
        total_invalid_timestamps=sum(s.invalid_timestamp_count for s in summaries),
        total_invalid_numeric_cells=sum(s.invalid_numeric_cell_count for s in summaries),
        combined_parquet_path=output_parquet_path,
        manifest_path=manifest_path,
    )

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "ingested_at_utc": datetime.now(tz=UTC).isoformat(),
                "total_rows": result.total_rows,
                "customer_count": result.customer_count,
                "total_invalid_timestamps": result.total_invalid_timestamps,
                "total_invalid_numeric_cells": result.total_invalid_numeric_cells,
                "workbooks": [s.__dict__ for s in summaries],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    return combined, result
