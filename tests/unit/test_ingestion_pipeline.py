"""Unit tests for the idempotent ingestion pipeline and CLI scripts."""

from __future__ import annotations

import functools
import http.server
import io
import threading
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from scripts.download_dataset import main as download_main
from scripts.ingest_dataset import main as ingest_main

from gridsmart.ingestion.config import IngestionSettings, load_ingestion_settings
from gridsmart.ingestion.manifest import load_manifest
from gridsmart.ingestion.pipeline import run_ingestion


def _build_sample_zip() -> tuple[bytes, bytes]:
    raw_bytes = (
        b'"";"MT_001";"MT_002"\n"2011-01-01 00:15:00";0;10,5\n"2011-01-01 00:30:00";1,25;11,0\n'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("LD2011_2014.txt", raw_bytes)
    return buf.getvalue(), raw_bytes


@contextmanager
def _serve_dir(directory: Path) -> Iterator[str]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.unit
def test_run_ingestion_is_idempotent_and_populates_manifest(tmp_path: Path) -> None:
    zip_bytes, raw_bytes = _build_sample_zip()
    serve_dir = tmp_path / "srv"
    serve_dir.mkdir()
    (serve_dir / "electricityloaddiagrams20112014.zip").write_bytes(zip_bytes)

    with _serve_dir(serve_dir) as base_url:
        base = load_ingestion_settings(Path("configs/ingestion.yaml"))
        settings: IngestionSettings = base.model_copy(
            update={
                "dataset": base.dataset.model_copy(
                    update={"archive_url": f"{base_url}/electricityloaddiagrams20112014.zip"}
                ),
                "paths": base.paths.model_copy(
                    update={
                        "raw_dir": tmp_path / "raw",
                        "log_file": tmp_path / "logs" / "ingestion.jsonl",
                    }
                ),
                "format": base.format.model_copy(
                    update={"expected_customers": 2, "expected_rows": 2}
                ),
            }
        )

        first = run_ingestion(settings)
        assert first.acquisition.downloaded is True
        assert first.parse_report.row_count == 2
        assert first.parse_report.customer_ids == ("MT_001", "MT_002")
        assert (settings.paths.raw_dir / "LD2011_2014.txt").read_bytes() == raw_bytes

        # Run a second time; raw files must not be re-downloaded or duplicated
        (serve_dir / "electricityloaddiagrams20112014.zip").unlink()
        second = run_ingestion(settings)
        assert second.acquisition.downloaded is False
        assert second.acquisition.extracted is False
        assert second.parse_report.row_count == 2

        manifest = load_manifest(settings.paths.manifest_path)
        assert manifest is not None
        assert len(manifest.extracted_files) == 1
        assert manifest.parsed_summary is not None
        assert manifest.parsed_summary.row_count == 2
        assert manifest.parsed_summary.customer_count == 2
        assert manifest.parsed_summary.first_timestamp == "2011-01-01 00:15:00"
        assert manifest.parsed_summary.last_timestamp == "2011-01-01 00:30:00"


@pytest.mark.unit
def test_ingestion_cli_scripts_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zip_bytes, _ = _build_sample_zip()
    serve_dir = tmp_path / "srv"
    serve_dir.mkdir()
    (serve_dir / "electricityloaddiagrams20112014.zip").write_bytes(zip_bytes)

    raw_dir = tmp_path / "raw"
    log_file = tmp_path / "logs" / "ingestion.jsonl"

    with _serve_dir(serve_dir) as base_url:
        monkeypatch.setenv("GRIDSMART_RAW_DIR", str(raw_dir))
        monkeypatch.setenv("GRIDSMART_INGESTION_LOG_FILE", str(log_file))
        monkeypatch.setenv(
            "GRIDSMART_DATASET_URL", f"{base_url}/electricityloaddiagrams20112014.zip"
        )

        assert download_main([]) == 0
        assert ingest_main([]) == 0
        assert log_file.exists()
        assert (raw_dir / "manifest.json").exists()
        assert (raw_dir / "SHA256SUMS.txt").exists()

    # Missing config path returns exit code 1 cleanly
    assert download_main(["--config", str(tmp_path / "missing.yaml")]) == 1
    assert ingest_main(["--config", str(tmp_path / "missing.yaml")]) == 1
