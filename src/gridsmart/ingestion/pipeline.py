"""Idempotent raw data acquisition and parsing pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from gridsmart.ingestion.config import IngestionSettings
from gridsmart.ingestion.downloader import AcquisitionResult, acquire_dataset
from gridsmart.ingestion.manifest import ParsedDatasetSummary, save_manifest
from gridsmart.ingestion.parser import ParseReport, RawDatasetParser
from gridsmart.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class IngestionResult:
    """Combined result of dataset acquisition, verification, and raw parsing."""

    acquisition: AcquisitionResult
    parse_report: ParseReport
    raw_file_path: Path


def run_ingestion(
    settings: IngestionSettings,
    *,
    force_download: bool = False,
) -> IngestionResult:
    """Execute idempotent raw dataset acquisition, checksum verification, and streaming parse."""
    acquisition = acquire_dataset(settings, force=force_download)
    raw_file_path = settings.paths.raw_dir / settings.dataset.raw_filename

    parser = RawDatasetParser(settings.format, settings.parser)
    parse_report = parser.validate_and_summarize(raw_file_path)

    if len(parse_report.customer_ids) != settings.format.expected_customers:
        logger.warning(
            "Parsed customer count differs from documented expectation",
            extra={
                "expected": settings.format.expected_customers,
                "actual": len(parse_report.customer_ids),
            },
        )
    if parse_report.row_count != settings.format.expected_rows:
        logger.warning(
            "Parsed row count differs from documented expectation",
            extra={
                "expected": settings.format.expected_rows,
                "actual": parse_report.row_count,
            },
        )

    summary = ParsedDatasetSummary(
        row_count=parse_report.row_count,
        total_record_count=parse_report.total_record_count,
        column_count=parse_report.column_count,
        customer_count=len(parse_report.customer_ids),
        first_timestamp=(
            parse_report.first_timestamp.strftime(settings.format.timestamp_format)
            if parse_report.first_timestamp
            else None
        ),
        last_timestamp=(
            parse_report.last_timestamp.strftime(settings.format.timestamp_format)
            if parse_report.last_timestamp
            else None
        ),
        first_customer_id=parse_report.customer_ids[0] if parse_report.customer_ids else None,
        last_customer_id=parse_report.customer_ids[-1] if parse_report.customer_ids else None,
        malformed_record_count=parse_report.malformed_record_count,
        verified_at_utc=datetime.now(tz=UTC).isoformat(),
    )

    updated_manifest = acquisition.manifest.model_copy(update={"parsed_summary": summary})
    save_manifest(updated_manifest, acquisition.manifest_path)

    return IngestionResult(
        acquisition=acquisition,
        parse_report=parse_report,
        raw_file_path=raw_file_path,
    )
