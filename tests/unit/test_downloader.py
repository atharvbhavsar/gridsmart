"""Unit tests for resilient dataset downloading, safe zip extraction, and manifests."""

from __future__ import annotations

import functools
import http.server
import io
import threading
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from gridsmart.exceptions import (
    ArchiveExtractionError,
    ChecksumVerificationError,
    DownloadError,
)
from gridsmart.ingestion.config import IngestionSettings, load_ingestion_settings
from gridsmart.ingestion.downloader import acquire_dataset, download_file, safe_extract_zip
from gridsmart.ingestion.manifest import compute_sha256, load_manifest, verify_sha256


def _build_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


@contextmanager
def _serve_handler(
    handler_cls: type[http.server.BaseHTTPRequestHandler],
) -> Iterator[str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()


def _make_test_settings(tmp_path: Path, archive_url: str) -> IngestionSettings:
    base = load_ingestion_settings(Path("configs/ingestion.yaml"))
    return base.model_copy(
        update={
            "dataset": base.dataset.model_copy(update={"archive_url": archive_url}),
            "paths": base.paths.model_copy(
                update={
                    "raw_dir": tmp_path / "raw",
                    "log_file": tmp_path / "logs" / "ingestion.jsonl",
                }
            ),
            "download": base.download.model_copy(
                update={"timeout_seconds": 2, "max_retries": 1, "backoff_seconds": 0.05}
            ),
        }
    )


@pytest.mark.unit
def test_acquire_dataset_downloads_extracts_and_is_idempotent(tmp_path: Path) -> None:
    sample_raw = b'"";"MT_001";"MT_002"\n"2011-01-01 00:15:00";0;12,5\n'
    zip_bytes = _build_zip_bytes(
        {
            "LD2011_2014.txt": sample_raw,
            "__MACOSX/._LD2011_2014.txt": b"appledouble",
        }
    )
    serve_dir = tmp_path / "server"
    serve_dir.mkdir()
    (serve_dir / "electricityloaddiagrams20112014.zip").write_bytes(zip_bytes)

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(serve_dir))
    with _serve_handler(handler) as base_url:
        settings = _make_test_settings(tmp_path, f"{base_url}/electricityloaddiagrams20112014.zip")

        first = acquire_dataset(settings)
        assert first.downloaded is True
        assert first.extracted is True
        assert first.archive_path.exists()
        assert (settings.paths.raw_dir / "LD2011_2014.txt").read_bytes() == sample_raw
        assert (settings.paths.raw_dir / "__MACOSX" / "._LD2011_2014.txt").exists()
        assert first.manifest_path.exists()
        assert first.checksum_path.exists()

        manifest = load_manifest(first.manifest_path)
        assert manifest is not None
        assert manifest.archive.sha256 == compute_sha256(first.archive_path)
        for item in manifest.extracted_files:
            verify_sha256(settings.paths.raw_dir / item.relative_path, item.sha256)

        # Remove served file so a second download attempt would fail if not idempotent
        (serve_dir / "electricityloaddiagrams20112014.zip").unlink()

        second = acquire_dataset(settings)
        assert second.downloaded is False
        assert second.extracted is False
        assert second.manifest.archive.sha256 == first.manifest.archive.sha256


@pytest.mark.unit
def test_corrupted_raw_file_triggers_reextraction_from_archive(tmp_path: Path) -> None:
    sample_raw = b'"";"MT_001"\n"2011-01-01 00:15:00";3,5\n'
    zip_bytes = _build_zip_bytes({"LD2011_2014.txt": sample_raw})
    serve_dir = tmp_path / "server"
    serve_dir.mkdir()
    (serve_dir / "electricityloaddiagrams20112014.zip").write_bytes(zip_bytes)

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(serve_dir))
    with _serve_handler(handler) as base_url:
        settings = _make_test_settings(tmp_path, f"{base_url}/electricityloaddiagrams20112014.zip")
        acquire_dataset(settings)

    raw_file = settings.paths.raw_dir / "LD2011_2014.txt"
    raw_file.write_bytes(b"corrupted")

    recovered = acquire_dataset(settings)
    assert recovered.downloaded is False
    assert recovered.extracted is True
    assert raw_file.read_bytes() == sample_raw


@pytest.mark.unit
def test_incomplete_download_cleans_up_part_file_and_raises(tmp_path: Path) -> None:
    class TruncatedHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            self.wfile.write(b"partial-data")

        def log_message(self, format: str, *args: object) -> None:
            return

    dest = tmp_path / "archive.zip"
    with (
        _serve_handler(TruncatedHandler) as base_url,
        pytest.raises(DownloadError, match="Incomplete download"),
    ):
        download_file(
            f"{base_url}/archive.zip",
            dest,
            timeout_seconds=2,
            max_retries=1,
            backoff_seconds=0.01,
        )

    assert not dest.exists()
    assert not dest.with_name("archive.zip.part").exists()


@pytest.mark.unit
def test_http_error_and_timeout_raise_download_error(tmp_path: Path) -> None:
    class SlowErrorHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/slow":
                time.sleep(1.5)
                self.send_response(200)
                self.end_headers()
                return
            self.send_response(503)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    with _serve_handler(SlowErrorHandler) as base_url:
        with pytest.raises(DownloadError, match="Failed to download"):
            download_file(
                f"{base_url}/fail",
                tmp_path / "fail.zip",
                timeout_seconds=2,
                max_retries=1,
                backoff_seconds=0.01,
            )

        with pytest.raises(DownloadError, match="Failed to download"):
            download_file(
                f"{base_url}/slow",
                tmp_path / "slow.zip",
                timeout_seconds=1,
                max_retries=0,
                backoff_seconds=0.0,
            )


@pytest.mark.unit
@pytest.mark.parametrize("bad_entry", ["../escape.txt", "/abs/path.txt", "C:drive.txt"])
def test_safe_extract_zip_blocks_path_traversal(tmp_path: Path, bad_entry: str) -> None:
    zip_path = tmp_path / "evil.zip"
    zip_path.write_bytes(_build_zip_bytes({bad_entry: b"evil"}))

    with pytest.raises(ArchiveExtractionError, match="Unsafe path|escapes"):
        safe_extract_zip(zip_path, tmp_path / "out")


@pytest.mark.unit
def test_safe_extract_zip_enforces_size_limit_and_valid_zip(tmp_path: Path) -> None:
    large_zip = tmp_path / "large.zip"
    large_zip.write_bytes(_build_zip_bytes({"LD2011_2014.txt": b"x" * 2048}))
    with pytest.raises(ArchiveExtractionError, match="exceeds limit"):
        safe_extract_zip(large_zip, tmp_path / "out", max_uncompressed_bytes=1024)

    not_zip = tmp_path / "plain.txt"
    not_zip.write_text("not a zip", encoding="utf-8")
    with pytest.raises(ArchiveExtractionError, match="not a valid ZIP"):
        safe_extract_zip(not_zip, tmp_path / "out2")


@pytest.mark.unit
def test_verify_sha256_raises_on_mismatch_and_missing_file(tmp_path: Path) -> None:
    target = tmp_path / "data.txt"
    target.write_text("hello", encoding="utf-8")
    with pytest.raises(ChecksumVerificationError, match="SHA-256 mismatch"):
        verify_sha256(target, "0" * 64)
    with pytest.raises(ChecksumVerificationError, match="file not found"):
        verify_sha256(tmp_path / "missing.txt", "0" * 64)


@pytest.mark.unit
def test_safe_extract_zip_rejects_symlink_and_crc_corrupted_archive(tmp_path: Path) -> None:
    symlink_zip = tmp_path / "symlink.zip"
    with zipfile.ZipFile(symlink_zip, "w") as zf:
        info = zipfile.ZipInfo("link.txt")
        info.create_system = 3
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "target.txt")

    with pytest.raises(ArchiveExtractionError, match="symlink"):
        safe_extract_zip(symlink_zip, tmp_path / "out_sym")

    # Build a valid ZIP then corrupt bytes inside the compressed payload to trigger CRC/zlib error
    corrupt_zip = tmp_path / "corrupt_crc.zip"
    payload = _build_zip_bytes({"LD2011_2014.txt": b"A" * 500})
    mutated = bytearray(payload)
    # Flip a byte in the compressed data region near offset 40 (well past local header signature)
    mutated[40] ^= 0xFF
    corrupt_zip.write_bytes(bytes(mutated))

    with pytest.raises(ArchiveExtractionError, match="Corrupted or unreadable ZIP"):
        safe_extract_zip(corrupt_zip, tmp_path / "out_crc")


@pytest.mark.unit
def test_acquire_dataset_raises_when_expected_raw_file_missing_from_archive(
    tmp_path: Path,
) -> None:
    zip_bytes = _build_zip_bytes({"unexpected.txt": b"data"})
    serve_dir = tmp_path / "server"
    serve_dir.mkdir()
    (serve_dir / "electricityloaddiagrams20112014.zip").write_bytes(zip_bytes)

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(serve_dir))
    with _serve_handler(handler) as base_url:
        settings = _make_test_settings(tmp_path, f"{base_url}/electricityloaddiagrams20112014.zip")
        with pytest.raises(ArchiveExtractionError, match="was not found"):
            acquire_dataset(settings)
