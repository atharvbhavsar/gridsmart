"""Memory-efficient streaming parser and validator for raw UCI load data."""

from __future__ import annotations

import csv
import math
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from gridsmart.exceptions import MalformedRecordError
from gridsmart.ingestion.config import DatasetFormatConfig, ParserConfig
from gridsmart.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class MalformedRecord:
    """Details of a single malformed record or cell encountered during parsing."""

    line_number: int
    column_index: int | None
    column_name: str | None
    reason: str
    raw_value: str


@dataclass(frozen=True)
class ParsedChunk:
    """A bounded batch of validated raw measurements."""

    customer_ids: tuple[str, ...]
    timestamps: list[datetime]
    rows: list[list[float]]
    start_line_number: int


@dataclass
class ParseReport:
    """Aggregated statistics and malformed record diagnostics from parsing a raw file."""

    file_path: Path
    row_count: int = 0
    column_count: int = 0
    customer_ids: tuple[str, ...] = ()
    first_timestamp: datetime | None = None
    last_timestamp: datetime | None = None
    malformed_record_count: int = 0
    malformed_records: list[MalformedRecord] = field(default_factory=list)

    @property
    def total_record_count(self) -> int:
        """Total data records encountered (parsed + rejected)."""
        return self.row_count + self.malformed_record_count


class RawDatasetParser:
    """Streaming, memory-bounded parser for semicolon-delimited UCI load files."""

    def __init__(
        self,
        format_config: DatasetFormatConfig,
        parser_config: ParserConfig | None = None,
    ) -> None:
        self.format_config = format_config
        self.parser_config = parser_config or ParserConfig()

    def _validate_header(self, header: list[str]) -> tuple[str, ...]:
        if len(header) < 2:
            raise MalformedRecordError(
                f"Header must contain timestamp column and at least one customer column; "
                f"found {len(header)} column(s)"
            )

        customer_ids = tuple(col.strip() for col in header[1:])
        if any(not cid for cid in customer_ids):
            raise MalformedRecordError("Header contains an empty customer identifier")
        if len(set(customer_ids)) != len(customer_ids):
            raise MalformedRecordError("Header contains duplicate customer identifiers")
        return customer_ids

    def _parse_numeric_cell(self, raw_value: str) -> float:
        text = raw_value.strip()
        if not text:
            raise ValueError("Empty numeric value")

        decimal_sep = self.format_config.decimal_separator
        if decimal_sep != "." and "." in text:
            raise ValueError(f"Unexpected '.' when configured decimal separator is {decimal_sep!r}")
        normalized = text if decimal_sep == "." else text.replace(decimal_sep, ".")
        value = float(normalized)
        if not math.isfinite(value):
            raise ValueError("Non-finite floating point value")
        return value

    def _parse_row(
        self,
        row: list[str],
        *,
        line_number: int,
        customer_ids: tuple[str, ...],
    ) -> tuple[datetime, list[float]] | MalformedRecord:
        expected_cols = len(customer_ids) + 1
        if len(row) != expected_cols:
            return MalformedRecord(
                line_number=line_number,
                column_index=None,
                column_name=None,
                reason=f"Expected {expected_cols} columns, found {len(row)}",
                raw_value=self.format_config.delimiter.join(row[:5]),
            )

        raw_ts = row[0].strip()
        try:
            ts = datetime.strptime(raw_ts, self.format_config.timestamp_format)
        except ValueError as exc:
            return MalformedRecord(
                line_number=line_number,
                column_index=0,
                column_name="timestamp",
                reason=f"Invalid timestamp: {exc}",
                raw_value=raw_ts,
            )

        values: list[float] = []
        for idx, raw_cell in enumerate(row[1:]):
            try:
                values.append(self._parse_numeric_cell(raw_cell))
            except ValueError as exc:
                return MalformedRecord(
                    line_number=line_number,
                    column_index=idx + 1,
                    column_name=customer_ids[idx],
                    reason=f"Invalid numeric value: {exc}",
                    raw_value=raw_cell,
                )

        return ts, values

    def iter_chunks(
        self,
        file_path: Path,
        *,
        report: ParseReport | None = None,
    ) -> Iterator[ParsedChunk]:
        """Yield validated chunks of raw measurements using bounded memory."""
        if not file_path.exists():
            raise FileNotFoundError(f"Raw dataset file not found: {file_path}")

        active_report = report if report is not None else ParseReport(file_path=file_path)

        with file_path.open("r", encoding=self.format_config.encoding, newline="") as handle:
            reader = csv.reader(
                handle,
                delimiter=self.format_config.delimiter,
                quotechar=self.format_config.quotechar,
            )
            try:
                header = next(reader)
            except StopIteration as exc:
                raise MalformedRecordError(f"Raw dataset file is empty: {file_path}") from exc

            customer_ids = self._validate_header(header)
            active_report.customer_ids = customer_ids
            active_report.column_count = len(header)

            chunk_timestamps: list[datetime] = []
            chunk_rows: list[list[float]] = []
            chunk_start_line = 2

            for line_number, row in enumerate(reader, start=2):
                parsed = self._parse_row(row, line_number=line_number, customer_ids=customer_ids)
                if isinstance(parsed, MalformedRecord):
                    active_report.malformed_record_count += 1
                    if (
                        len(active_report.malformed_records)
                        < self.parser_config.max_reported_errors
                    ):
                        active_report.malformed_records.append(parsed)
                    if self.parser_config.strict:
                        raise MalformedRecordError(
                            f"Malformed record at line {parsed.line_number} "
                            f"(column={parsed.column_name}): {parsed.reason} "
                            f"[value={parsed.raw_value!r}]"
                        )
                    continue

                ts, values = parsed
                if active_report.first_timestamp is None:
                    active_report.first_timestamp = ts
                active_report.last_timestamp = ts
                active_report.row_count += 1

                chunk_timestamps.append(ts)
                chunk_rows.append(values)

                if len(chunk_rows) >= self.parser_config.chunk_size_rows:
                    yield ParsedChunk(
                        customer_ids=customer_ids,
                        timestamps=chunk_timestamps,
                        rows=chunk_rows,
                        start_line_number=chunk_start_line,
                    )
                    chunk_timestamps = []
                    chunk_rows = []
                    chunk_start_line = line_number + 1

            if chunk_rows:
                yield ParsedChunk(
                    customer_ids=customer_ids,
                    timestamps=chunk_timestamps,
                    rows=chunk_rows,
                    start_line_number=chunk_start_line,
                )

    def validate_and_summarize(self, file_path: Path) -> ParseReport:
        """Stream through the entire raw file and return a ParseReport without retaining rows."""
        report = ParseReport(file_path=file_path)
        for _chunk in self.iter_chunks(file_path, report=report):
            pass

        logger.info(
            "Raw dataset parsing completed",
            extra={
                "file_path": str(file_path),
                "row_count": report.row_count,
                "total_record_count": report.total_record_count,
                "customer_count": len(report.customer_ids),
                "malformed_record_count": report.malformed_record_count,
            },
        )
        return report
