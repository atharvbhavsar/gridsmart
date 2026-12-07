"""Data ingestion package for GridSmart."""

from gridsmart.ingestion.config import IngestionSettings, load_ingestion_settings
from gridsmart.ingestion.downloader import AcquisitionResult, acquire_dataset
from gridsmart.ingestion.manifest import DatasetManifest, compute_sha256, verify_sha256
from gridsmart.ingestion.parser import MalformedRecord, ParsedChunk, ParseReport, RawDatasetParser
from gridsmart.ingestion.pipeline import IngestionResult, run_ingestion

__all__ = [
    "AcquisitionResult",
    "DatasetManifest",
    "IngestionResult",
    "IngestionSettings",
    "MalformedRecord",
    "ParseReport",
    "ParsedChunk",
    "RawDatasetParser",
    "acquire_dataset",
    "compute_sha256",
    "load_ingestion_settings",
    "run_ingestion",
    "verify_sha256",
]
