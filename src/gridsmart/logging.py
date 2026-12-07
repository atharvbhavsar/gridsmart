"""Structured application logging for GridSmart."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

from gridsmart.config import LoggingConfig

_STANDARD_RECORD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


_SENSITIVE_KEY_TOKENS = (
    "password",
    "passwd",
    "secret",
    "api_key",
    "x-api-key",
    "token",
    "authorization",
)


def _redact_sensitive(value: Any) -> Any:
    """Recursively mask sensitive credential fields in structured log contexts."""
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(tok in key_lower for tok in _SENSITIVE_KEY_TOKENS):
                redacted[str(k)] = "[REDACTED]"
            else:
                redacted[str(k)] = _redact_sensitive(v)
        return redacted
    if isinstance(value, list):
        return [_redact_sensitive(item) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON objects."""

    def __init__(self, *, include_timestamp: bool = True) -> None:
        super().__init__()
        self.include_timestamp = include_timestamp

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {}
        if self.include_timestamp:
            payload["timestamp"] = datetime.fromtimestamp(record.created, tz=UTC).isoformat()
        payload["level"] = record.levelname
        payload["logger"] = record.name
        payload["message"] = record.getMessage()

        raw_extras = {
            key: value
            for key, value in record.__dict__.items()
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_")
        }
        if raw_extras:
            payload["context"] = _redact_sensitive(raw_extras)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


class ConsoleFormatter(logging.Formatter):
    """Human-readable structured formatter for local development."""

    def __init__(self, *, include_timestamp: bool = True) -> None:
        super().__init__()
        self.include_timestamp = include_timestamp

    def format(self, record: logging.LogRecord) -> str:
        parts: list[str] = []
        if self.include_timestamp:
            ts = datetime.fromtimestamp(record.created, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            parts.append(ts)
        parts.append(f"[{record.levelname}]")
        parts.append(f"{record.name}:")
        parts.append(record.getMessage())

        extras = {
            key: _redact_sensitive(value)
            for key, value in record.__dict__.items()
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_")
        }
        if extras:
            context_str = " ".join(f"{k}={v}" for k, v in sorted(extras.items()))
            parts.append(f"| {context_str}")

        line = " ".join(parts)
        if record.exc_info:
            line = f"{line}\n{self.formatException(record.exc_info)}"
        return line


def configure_logging(
    config: LoggingConfig | None = None,
    *,
    stream: IO[str] | None = None,
    log_file: Path | None = None,
    logger_name: str = "gridsmart",
) -> logging.Logger:
    """Configure and return the root GridSmart logger."""
    cfg = config or LoggingConfig()
    logger = logging.getLogger(logger_name)
    logger.setLevel(getattr(logging, cfg.level))
    logger.propagate = False

    for existing_handler in list(logger.handlers):
        logger.removeHandler(existing_handler)
        existing_handler.close()

    formatter: logging.Formatter
    if cfg.format == "json":
        formatter = JsonFormatter(include_timestamp=cfg.include_timestamp)
    else:
        formatter = ConsoleFormatter(include_timestamp=cfg.include_timestamp)

    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setLevel(getattr(logging, cfg.level))
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(getattr(logging, cfg.level))
        file_handler.setFormatter(JsonFormatter(include_timestamp=cfg.include_timestamp))
        logger.addHandler(file_handler)

    return logger


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced child logger under the gridsmart hierarchy."""
    if name == "gridsmart" or name.startswith("gridsmart."):
        return logging.getLogger(name)
    return logging.getLogger(f"gridsmart.{name}")
