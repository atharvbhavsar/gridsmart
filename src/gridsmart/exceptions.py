"""Custom exceptions for GridSmart."""


class GridSmartError(Exception):
    """Base exception for all GridSmart application errors."""


class ConfigurationError(GridSmartError):
    """Raised when application configuration is missing or invalid."""


class DatabaseConnectionError(GridSmartError):
    """Raised when connecting to or querying the database fails."""


class IngestionError(GridSmartError):
    """Base exception for raw data acquisition and ingestion errors."""


class DownloadError(IngestionError):
    """Raised when downloading the dataset archive fails after retries."""


class ArchiveExtractionError(IngestionError):
    """Raised when archive validation or extraction fails."""


class ChecksumVerificationError(IngestionError):
    """Raised when file SHA-256 checksum verification fails."""


class MalformedRecordError(IngestionError):
    """Raised when a raw dataset record violates the expected format."""


class ProcessingError(GridSmartError):
    """Base exception for data cleaning and processing failures."""


class DataValidationError(ProcessingError):
    """Raised when cleaned data fails mandatory quality validation checks."""
