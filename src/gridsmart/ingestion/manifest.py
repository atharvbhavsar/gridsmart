"""SHA-256 checksum utilities and dataset metadata manifest."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from gridsmart.exceptions import ChecksumVerificationError
from gridsmart.ingestion.config import IngestionSettings


class FileArtifactMetadata(BaseModel):
    """Recorded metadata and integrity checksum for a raw file."""

    filename: str = Field(min_length=1)
    relative_path: str = Field(min_length=1)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(min_length=64, max_length=64)


class DatasetDocumentationMetadata(BaseModel):
    """Official dataset format and convention documentation stored in the manifest."""

    file_format: str
    encoding: str
    delimiter: str
    decimal_separator: str
    timestamp_format: str
    timezone: str
    measurement_unit: str
    kwh_conversion_divisor: float
    sampling_interval_minutes: int
    dst_convention: str
    missing_values_note: str
    pre_creation_zeros_note: str
    creators: list[str]
    last_updated: str


class ParsedDatasetSummary(BaseModel):
    """Summary statistics produced by parsing the raw dataset without modification."""

    row_count: int = Field(ge=0)
    total_record_count: int = Field(ge=0)
    column_count: int = Field(ge=0)
    customer_count: int = Field(ge=0)
    first_timestamp: str | None = None
    last_timestamp: str | None = None
    first_customer_id: str | None = None
    last_customer_id: str | None = None
    malformed_record_count: int = Field(default=0, ge=0)
    verified_at_utc: str = Field(min_length=1)


class DatasetManifest(BaseModel):
    """Complete provenance and integrity manifest for the raw dataset."""

    schema_version: str = "1.0"
    dataset_name: str
    uci_id: int
    doi: str
    source_page_url: str
    archive_url: str
    retrieved_at_utc: str
    documentation: DatasetDocumentationMetadata
    archive: FileArtifactMetadata
    extracted_files: list[FileArtifactMetadata]
    parsed_summary: ParsedDatasetSummary | None = None


def compute_sha256(file_path: Path, *, chunk_size: int = 1_048_576) -> str:
    """Compute a streaming SHA-256 hex digest for a file."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_sha256(file_path: Path, expected_sha256: str) -> None:
    """Verify a file matches the expected SHA-256 hex digest."""
    if not file_path.exists():
        raise ChecksumVerificationError(f"Cannot verify checksum; file not found: {file_path}")
    actual = compute_sha256(file_path)
    if actual.lower() != expected_sha256.lower():
        raise ChecksumVerificationError(
            f"SHA-256 mismatch for {file_path}: expected {expected_sha256}, got {actual}"
        )


def build_file_metadata(file_path: Path, *, base_dir: Path | None = None) -> FileArtifactMetadata:
    """Collect file size, relative path, and SHA-256 checksum."""
    resolved = file_path.resolve()
    if base_dir is not None:
        try:
            rel = resolved.relative_to(base_dir.resolve()).as_posix()
        except ValueError:
            rel = file_path.as_posix()
    else:
        rel = file_path.as_posix()
    return FileArtifactMetadata(
        filename=file_path.name,
        relative_path=rel,
        size_bytes=file_path.stat().st_size,
        sha256=compute_sha256(file_path),
    )


def write_checksums_file(
    checksum_path: Path,
    artifacts: list[FileArtifactMetadata],
) -> None:
    """Write SHA-256 checksums in standard `<sha256>  <relative_path>` format."""
    checksum_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{item.sha256}  {item.relative_path}" for item in artifacts]
    checksum_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_manifest(manifest_path: Path) -> DatasetManifest | None:
    """Load an existing manifest if present, or return None."""
    if not manifest_path.exists():
        return None
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    return DatasetManifest.model_validate(raw)


def build_manifest(
    settings: IngestionSettings,
    *,
    archive_path: Path,
    extracted_paths: list[Path],
    retrieved_at_utc: str | None = None,
    parsed_summary: ParsedDatasetSummary | None = None,
    base_dir: Path | None = None,
) -> DatasetManifest:
    """Construct a validated DatasetManifest from raw files on disk."""
    timestamp = retrieved_at_utc or datetime.now(tz=UTC).isoformat()
    archive_meta = build_file_metadata(archive_path, base_dir=base_dir)
    extracted_meta = [
        build_file_metadata(path, base_dir=base_dir) for path in sorted(extracted_paths)
    ]

    docs = DatasetDocumentationMetadata(
        file_format=settings.format.file_format,
        encoding=settings.format.encoding,
        delimiter=settings.format.delimiter,
        decimal_separator=settings.format.decimal_separator,
        timestamp_format=settings.format.timestamp_format,
        timezone=settings.format.timezone,
        measurement_unit=settings.format.measurement_unit,
        kwh_conversion_divisor=settings.format.kwh_conversion_divisor,
        sampling_interval_minutes=settings.format.sampling_interval_minutes,
        dst_convention=settings.format.dst_convention,
        missing_values_note=settings.format.missing_values_note,
        pre_creation_zeros_note=settings.format.pre_creation_zeros_note,
        creators=settings.dataset.creators,
        last_updated=settings.dataset.last_updated,
    )

    return DatasetManifest(
        dataset_name=settings.dataset.name,
        uci_id=settings.dataset.uci_id,
        doi=settings.dataset.doi,
        source_page_url=settings.dataset.source_page_url,
        archive_url=settings.dataset.archive_url,
        retrieved_at_utc=timestamp,
        documentation=docs,
        archive=archive_meta,
        extracted_files=extracted_meta,
        parsed_summary=parsed_summary,
    )


def save_manifest(manifest: DatasetManifest, manifest_path: Path) -> None:
    """Atomically write the manifest JSON file to disk."""
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(manifest_path)
