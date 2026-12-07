"""Unit tests for streaming raw dataset parsing and malformed record detection."""

from __future__ import annotations

from pathlib import Path

import pytest

from gridsmart.exceptions import MalformedRecordError
from gridsmart.ingestion.config import DatasetFormatConfig, ParserConfig, load_ingestion_settings
from gridsmart.ingestion.parser import RawDatasetParser


def _format_cfg() -> DatasetFormatConfig:
    return load_ingestion_settings(Path("configs/ingestion.yaml")).format


@pytest.mark.unit
def test_parser_streams_chunks_and_preserves_customer_ids_and_values(tmp_path: Path) -> None:
    raw = tmp_path / "sample.txt"
    raw.write_text(
        '"";"MT_001";"MT_002";"MT_370"\n'
        '"2011-01-01 00:15:00";0;12,5;0\n'
        '"2011-01-01 00:30:00";1,25;13,75;0\n'
        '"2011-01-01 00:45:00";2,5;14;100,125\n'
        '"2011-01-01 01:00:00";0;0;50,5\n'
        '"2011-01-01 01:15:00";3,125;15,0;49,875\n',
        encoding="utf-8",
    )

    parser = RawDatasetParser(_format_cfg(), ParserConfig(chunk_size_rows=2, strict=True))
    chunks = list(parser.iter_chunks(raw))

    assert [len(c.rows) for c in chunks] == [2, 2, 1]
    assert chunks[0].customer_ids == ("MT_001", "MT_002", "MT_370")
    assert chunks[0].rows[0] == [0.0, 12.5, 0.0]
    assert chunks[0].rows[1] == [1.25, 13.75, 0.0]
    assert chunks[2].rows[0] == [3.125, 15.0, 49.875]

    report = parser.validate_and_summarize(raw)
    assert report.row_count == 5
    assert report.column_count == 4
    assert report.customer_ids == ("MT_001", "MT_002", "MT_370")
    assert report.malformed_record_count == 0
    assert report.first_timestamp is not None
    assert report.first_timestamp.strftime("%Y-%m-%d %H:%M:%S") == "2011-01-01 00:15:00"
    assert report.last_timestamp is not None
    assert report.last_timestamp.strftime("%Y-%m-%d %H:%M:%S") == "2011-01-01 01:15:00"


@pytest.mark.unit
@pytest.mark.parametrize(
    ("content", "match"),
    [
        ("", "empty"),
        ('"only_timestamp"\n', "at least one customer"),
        ('"";"MT_001";""\n', "empty customer identifier"),
        ('"";"MT_001";"MT_001"\n', "duplicate customer identifiers"),
    ],
)
def test_parser_rejects_invalid_headers(tmp_path: Path, content: str, match: str) -> None:
    raw = tmp_path / "bad_header.txt"
    raw.write_text(content, encoding="utf-8")
    parser = RawDatasetParser(_format_cfg(), ParserConfig(strict=True))
    with pytest.raises(MalformedRecordError, match=match):
        parser.validate_and_summarize(raw)


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_row",
    [
        '"2011-01-01 00:15:00";1,0\n',  # wrong column count
        '"2011/01/01 00:15:00";1,0;2,0\n',  # invalid timestamp
        '"2011-01-01 00:15:00";abc;2,0\n',  # non-numeric
        '"2011-01-01 00:15:00";;2,0\n',  # empty cell
        '"2011-01-01 00:15:00";NaN;2,0\n',  # NaN
        '"2011-01-01 00:15:00";1.5;2,0\n',  # wrong decimal separator
    ],
)
def test_parser_detects_malformed_rows_in_strict_and_non_strict_modes(
    tmp_path: Path, bad_row: str
) -> None:
    raw = tmp_path / "malformed.txt"
    raw.write_text(
        '"";"MT_001";"MT_002"\n' + bad_row + '"2011-01-01 00:30:00";3,0;4,0\n',
        encoding="utf-8",
    )

    strict_parser = RawDatasetParser(_format_cfg(), ParserConfig(strict=True))
    with pytest.raises(MalformedRecordError, match="line 2"):
        strict_parser.validate_and_summarize(raw)

    lenient_parser = RawDatasetParser(_format_cfg(), ParserConfig(strict=False))
    report = lenient_parser.validate_and_summarize(raw)
    assert report.malformed_record_count == 1
    assert report.row_count == 1
    assert report.total_record_count == 2
    assert len(report.malformed_records) == 1
    assert report.malformed_records[0].line_number == 2


@pytest.mark.unit
def test_parser_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    parser = RawDatasetParser(_format_cfg(), ParserConfig(strict=True))
    with pytest.raises(FileNotFoundError, match="Raw dataset file not found"):
        parser.validate_and_summarize(tmp_path / "missing.txt")


@pytest.mark.unit
@pytest.mark.parametrize(
    "wrong_delimiter_content",
    [
        '"","MT_001","MT_002"\n"2011-01-01 00:15:00",1,5,2,5\n',  # comma delimiter
        '""\t"MT_001"\t"MT_002"\n"2011-01-01 00:15:00"\t1,5\t2,5\n',  # tab delimiter
    ],
)
def test_parser_rejects_incorrect_delimiter(tmp_path: Path, wrong_delimiter_content: str) -> None:
    raw = tmp_path / "wrong_delim.txt"
    raw.write_text(wrong_delimiter_content, encoding="utf-8")
    parser = RawDatasetParser(_format_cfg(), ParserConfig(strict=True))
    with pytest.raises(MalformedRecordError, match="at least one customer column"):
        parser.validate_and_summarize(raw)


@pytest.mark.unit
def test_parser_supports_dot_decimal_configuration_and_reconciles_counts(tmp_path: Path) -> None:
    dot_fmt = _format_cfg().model_copy(update={"decimal_separator": "."})
    raw = tmp_path / "dot_decimals.txt"
    raw.write_text(
        '"";"MT_001";"MT_002"\n'
        '"2011-01-01 00:15:00";12.5;0.25\n'
        '"2011-01-01 00:30:00";12,5;0.5\n'
        '"2011-01-01 00:45:00";1.0;2.0\n',
        encoding="utf-8",
    )

    parser = RawDatasetParser(dot_fmt, ParserConfig(strict=False))
    chunks = list(parser.iter_chunks(raw))
    assert len(chunks) == 1
    assert chunks[0].rows == [[12.5, 0.25], [1.0, 2.0]]

    report = parser.validate_and_summarize(raw)
    assert report.row_count == 2
    assert report.malformed_record_count == 1
    assert report.total_record_count == 3
    assert report.row_count + report.malformed_record_count == report.total_record_count
