"""Unit tests for structured application logging."""

from __future__ import annotations

import io
import json

import pytest

from gridsmart.config import LoggingConfig
from gridsmart.logging import configure_logging, get_logger


@pytest.mark.unit
def test_json_logging_outputs_valid_structured_record() -> None:
    stream = io.StringIO()
    logger = configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        stream=stream,
        logger_name="gridsmart.test_json",
    )

    logger.info("Pipeline started", extra={"component": "init", "attempt": 1})
    raw_line = stream.getvalue().strip()
    payload = json.loads(raw_line)

    assert payload["level"] == "INFO"
    assert payload["logger"] == "gridsmart.test_json"
    assert payload["message"] == "Pipeline started"
    assert "timestamp" in payload
    assert payload["context"] == {"component": "init", "attempt": 1}


@pytest.mark.unit
def test_json_logging_without_timestamp() -> None:
    stream = io.StringIO()
    logger = configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=False),
        stream=stream,
        logger_name="gridsmart.test_no_ts",
    )

    logger.warning("Low disk space")
    payload = json.loads(stream.getvalue().strip())
    assert "timestamp" not in payload
    assert payload["level"] == "WARNING"
    assert payload["message"] == "Low disk space"


@pytest.mark.unit
def test_console_logging_format_and_context() -> None:
    stream = io.StringIO()
    logger = configure_logging(
        LoggingConfig(level="DEBUG", format="console", include_timestamp=False),
        stream=stream,
        logger_name="gridsmart.test_console",
    )

    logger.debug("Checking config", extra={"env": "dev", "port": 5432})
    output = stream.getvalue().strip()
    assert output == "[DEBUG] gridsmart.test_console: Checking config | env=dev port=5432"


@pytest.mark.unit
def test_log_level_filtering() -> None:
    stream = io.StringIO()
    logger = configure_logging(
        LoggingConfig(level="WARNING", format="json", include_timestamp=False),
        stream=stream,
        logger_name="gridsmart.test_level",
    )

    logger.info("Should be filtered out")
    assert stream.getvalue() == ""

    logger.error("Should be emitted")
    payload = json.loads(stream.getvalue().strip())
    assert payload["level"] == "ERROR"
    assert payload["message"] == "Should be emitted"


@pytest.mark.unit
def test_exception_traceback_is_recorded_in_json() -> None:
    stream = io.StringIO()
    logger = configure_logging(
        LoggingConfig(level="ERROR", format="json", include_timestamp=False),
        stream=stream,
        logger_name="gridsmart.test_exc",
    )

    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("Unhandled error")

    payload = json.loads(stream.getvalue().strip())
    assert payload["level"] == "ERROR"
    assert "ValueError: boom" in payload["exception"]


@pytest.mark.unit
def test_get_logger_prefixes_hierarchy() -> None:
    child = get_logger("ingestion.loader")
    prefixed = get_logger("gridsmart.ingestion.loader")
    root = get_logger("gridsmart")

    assert child.name == "gridsmart.ingestion.loader"
    assert prefixed.name == "gridsmart.ingestion.loader"
    assert root.name == "gridsmart"
