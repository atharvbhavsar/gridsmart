"""Resilient dataset download, safe archive extraction, and manifest generation."""

from __future__ import annotations

import shutil
import stat
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from gridsmart.exceptions import (
    ArchiveExtractionError,
    ChecksumVerificationError,
    DownloadError,
)
from gridsmart.ingestion.config import IngestionSettings
from gridsmart.ingestion.manifest import (
    DatasetManifest,
    build_manifest,
    load_manifest,
    save_manifest,
    verify_sha256,
    write_checksums_file,
)
from gridsmart.logging import get_logger

logger = get_logger(__name__)

_ALLOWED_URL_SCHEMES = frozenset({"http", "https"})


@dataclass(frozen=True)
class AcquisitionResult:
    """Outcome of dataset acquisition and integrity verification."""

    archive_path: Path
    extracted_files: list[Path]
    manifest_path: Path
    checksum_path: Path
    manifest: DatasetManifest
    downloaded: bool
    extracted: bool


def _validate_download_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in _ALLOWED_URL_SCHEMES or not parsed.netloc:
        raise DownloadError(f"Unsupported or invalid download URL: {url!r}")


def download_file(
    url: str,
    destination: Path,
    *,
    timeout_seconds: int = 60,
    max_retries: int = 3,
    backoff_seconds: float = 2.0,
    chunk_size_bytes: int = 1_048_576,
    user_agent: str = "GridSmart-Ingestion/0.1.0",
) -> Path:
    """Download a file atomically with retries, timeout handling, and size verification."""
    _validate_download_url(url)
    destination.parent.mkdir(parents=True, exist_ok=True)
    part_path = destination.with_name(f"{destination.name}.part")

    last_error: Exception | None = None
    total_attempts = max_retries + 1

    for attempt in range(1, total_attempts + 1):
        try:
            logger.info(
                "Starting dataset archive download",
                extra={"url": url, "attempt": attempt, "max_attempts": total_attempts},
            )
            request = urllib.request.Request(url, headers={"User-Agent": user_agent})  # noqa: S310
            bytes_written = 0

            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310
                status = getattr(response, "status", 200)
                if status >= 400:
                    raise DownloadError(f"HTTP error {status} while downloading {url}")

                content_length_raw = response.headers.get("Content-Length")
                expected_size = int(content_length_raw) if content_length_raw else None

                with part_path.open("wb") as handle:
                    while chunk := response.read(chunk_size_bytes):
                        handle.write(chunk)
                        bytes_written += len(chunk)

            if bytes_written == 0:
                raise DownloadError(f"Downloaded empty response from {url}")
            if expected_size is not None and bytes_written != expected_size:
                raise DownloadError(
                    f"Incomplete download from {url}: expected {expected_size} bytes, "
                    f"received {bytes_written} bytes"
                )

            part_path.replace(destination)
            logger.info(
                "Dataset archive downloaded successfully",
                extra={"destination": str(destination), "size_bytes": bytes_written},
            )
            return destination
        except (
            urllib.error.URLError,
            urllib.error.HTTPError,
            TimeoutError,
            OSError,
            ValueError,
            DownloadError,
        ) as exc:
            last_error = exc
            if part_path.exists():
                part_path.unlink(missing_ok=True)
            logger.warning(
                "Dataset download attempt failed",
                extra={"attempt": attempt, "max_attempts": total_attempts, "error": str(exc)},
            )
            if attempt < total_attempts and backoff_seconds > 0:
                time.sleep(backoff_seconds * attempt)

    raise DownloadError(
        f"Failed to download {url} after {total_attempts} attempt(s): {last_error}"
    ) from last_error


def _validate_zip_member(member: zipfile.ZipInfo, dest_dir: Path) -> Path:
    """Validate that a ZIP member cannot escape dest_dir or create symlinks."""
    if stat.S_ISLNK(member.external_attr >> 16):
        raise ArchiveExtractionError(f"Refusing to extract symlink entry: {member.filename}")

    normalized = member.filename.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or ".." in pure.parts or ":" in normalized:
        raise ArchiveExtractionError(f"Unsafe path detected in archive entry: {member.filename}")

    target = (dest_dir / pure).resolve()
    dest_resolved = dest_dir.resolve()
    try:
        target.relative_to(dest_resolved)
    except ValueError as exc:
        raise ArchiveExtractionError(
            f"Archive entry escapes target directory: {member.filename}"
        ) from exc
    return target


def safe_extract_zip(
    archive_path: Path,
    dest_dir: Path,
    *,
    max_uncompressed_bytes: int = 1_073_741_824,
    chunk_size_bytes: int = 1_048_576,
) -> list[Path]:
    """Safely extract a ZIP archive into dest_dir while preserving the original archive."""
    if not archive_path.exists():
        raise ArchiveExtractionError(f"Archive file not found: {archive_path}")
    if not zipfile.is_zipfile(archive_path):
        raise ArchiveExtractionError(f"File is not a valid ZIP archive: {archive_path}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    extracted_paths: list[Path] = []

    with tempfile.TemporaryDirectory(prefix="gridsmart_extract_", dir=dest_dir) as staging_name:
        staging_dir = Path(staging_name)
        total_uncompressed = 0

        try:
            with zipfile.ZipFile(archive_path, "r") as zf:
                members = zf.infolist()
                if not members:
                    raise ArchiveExtractionError(f"ZIP archive is empty: {archive_path}")

                declared_total = sum(m.file_size for m in members if not m.is_dir())
                if declared_total > max_uncompressed_bytes:
                    raise ArchiveExtractionError(
                        f"Archive uncompressed size ({declared_total} bytes) exceeds limit "
                        f"({max_uncompressed_bytes} bytes)"
                    )

                for member in members:
                    # Validate against final dest_dir and compute staging target
                    _validate_zip_member(member, dest_dir)
                    staging_target = _validate_zip_member(member, staging_dir)

                    if member.is_dir():
                        staging_target.mkdir(parents=True, exist_ok=True)
                        continue

                    staging_target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(member, "r") as src, staging_target.open("wb") as dst:
                        while chunk := src.read(chunk_size_bytes):
                            total_uncompressed += len(chunk)
                            if total_uncompressed > max_uncompressed_bytes:
                                raise ArchiveExtractionError(
                                    "Actual decompressed bytes exceed safety ceiling "
                                    f"({max_uncompressed_bytes} bytes)"
                                )
                            dst.write(chunk)

                    final_target = (
                        dest_dir / PurePosixPath(member.filename.replace("\\", "/"))
                    ).resolve()
                    final_target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(staging_target), str(final_target))
                    extracted_paths.append(final_target)
        except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, OSError) as exc:
            raise ArchiveExtractionError(
                f"Corrupted or unreadable ZIP archive {archive_path}: {exc}"
            ) from exc

    if not extracted_paths:
        raise ArchiveExtractionError(f"No files extracted from archive: {archive_path}")

    logger.info(
        "Archive extracted safely",
        extra={"archive": str(archive_path), "file_count": len(extracted_paths)},
    )
    return sorted(extracted_paths)


def _existing_artifacts_valid(
    settings: IngestionSettings,
    archive_path: Path,
    raw_file_path: Path,
) -> DatasetManifest | None:
    """Return existing manifest if archive and raw file pass SHA-256 verification."""
    manifest_path = settings.paths.manifest_path
    if not (manifest_path.exists() and archive_path.exists() and raw_file_path.exists()):
        return None

    try:
        manifest = load_manifest(manifest_path)
        if manifest is None:
            return None
        verify_sha256(archive_path, manifest.archive.sha256)
        raw_dir = settings.paths.raw_dir
        extracted_targets = [raw_dir / item.relative_path for item in manifest.extracted_files]
        if raw_file_path.resolve() not in {p.resolve() for p in extracted_targets}:
            return None
        for item in manifest.extracted_files:
            verify_sha256(raw_dir / item.relative_path, item.sha256)
        return manifest
    except (ChecksumVerificationError, ValueError) as exc:
        logger.warning(
            "Existing raw artifacts failed integrity verification; reacquiring",
            extra={"error": str(exc)},
        )
        return None


def acquire_dataset(
    settings: IngestionSettings,
    *,
    force: bool = False,
) -> AcquisitionResult:
    """Acquire the raw dataset archive, extract it safely, and write checksums + manifest.

    Idempotent by default: if existing archive, extracted files, and manifest pass
    SHA-256 verification, avoids re-downloading or overwriting raw files.
    """
    raw_dir = settings.paths.raw_dir
    raw_dir.mkdir(parents=True, exist_ok=True)

    archive_path = raw_dir / settings.dataset.archive_filename
    raw_file_path = raw_dir / settings.dataset.raw_filename
    manifest_path = settings.paths.manifest_path
    checksum_path = settings.paths.checksum_path

    if not force:
        existing = _existing_artifacts_valid(settings, archive_path, raw_file_path)
        if existing is not None:
            extracted_paths = [raw_dir / item.relative_path for item in existing.extracted_files]
            if not checksum_path.exists():
                write_checksums_file(checksum_path, [existing.archive, *existing.extracted_files])
            logger.info(
                "Existing raw dataset verified via SHA-256; skipping download and extraction",
                extra={"archive": str(archive_path), "raw_file": str(raw_file_path)},
            )
            return AcquisitionResult(
                archive_path=archive_path,
                extracted_files=extracted_paths,
                manifest_path=manifest_path,
                checksum_path=checksum_path,
                manifest=existing,
                downloaded=False,
                extracted=False,
            )

    downloaded = False
    if force or not archive_path.exists() or not zipfile.is_zipfile(archive_path):
        download_file(
            settings.dataset.archive_url,
            archive_path,
            timeout_seconds=settings.download.timeout_seconds,
            max_retries=settings.download.max_retries,
            backoff_seconds=settings.download.backoff_seconds,
            chunk_size_bytes=settings.download.chunk_size_bytes,
            user_agent=settings.download.user_agent,
        )
        downloaded = True

    extracted_paths = safe_extract_zip(
        archive_path,
        raw_dir,
        max_uncompressed_bytes=settings.download.max_uncompressed_bytes,
        chunk_size_bytes=settings.download.chunk_size_bytes,
    )
    if raw_file_path not in extracted_paths and not raw_file_path.exists():
        raise ArchiveExtractionError(
            f"Expected raw file {settings.dataset.raw_filename} was not found in {archive_path}"
        )

    manifest = build_manifest(
        settings,
        archive_path=archive_path,
        extracted_paths=extracted_paths,
        base_dir=raw_dir,
    )
    write_checksums_file(checksum_path, [manifest.archive, *manifest.extracted_files])
    save_manifest(manifest, manifest_path)

    logger.info(
        "Dataset manifest and SHA-256 checksums recorded",
        extra={
            "manifest_path": str(manifest_path),
            "checksum_path": str(checksum_path),
            "archive_sha256": manifest.archive.sha256,
        },
    )
    return AcquisitionResult(
        archive_path=archive_path,
        extracted_files=extracted_paths,
        manifest_path=manifest_path,
        checksum_path=checksum_path,
        manifest=manifest,
        downloaded=downloaded,
        extracted=True,
    )
