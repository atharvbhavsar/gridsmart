"""Database engine factory and connectivity verification helpers."""

from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from gridsmart.config import DatabaseConfig
from gridsmart.exceptions import DatabaseConnectionError
from gridsmart.logging import get_logger

logger = get_logger(__name__)


def create_db_engine(config: DatabaseConfig, *, connect_timeout: int = 5) -> Engine:
    """Create a SQLAlchemy engine from validated database configuration."""
    return create_engine(
        config.sqlalchemy_url(),
        pool_size=config.pool_size,
        max_overflow=config.max_overflow,
        echo=config.echo,
        pool_pre_ping=True,
        connect_args={"connect_timeout": connect_timeout},
    )


def check_database_connection(config: DatabaseConfig) -> str:
    """Execute a lightweight query to verify PostgreSQL connectivity.

    Returns the database server version string on success, or raises
    DatabaseConnectionError on failure.
    """
    engine = create_db_engine(config)
    try:
        with engine.connect() as conn:
            version_str = conn.execute(text("SELECT version()")).scalar_one()
        logger.info(
            "Database connection verified",
            extra={"host": config.host, "port": config.port, "database": config.name},
        )
        return str(version_str)
    except SQLAlchemyError as exc:
        logger.error(
            "Database connection check failed",
            extra={"host": config.host, "port": config.port, "database": config.name},
        )
        raise DatabaseConnectionError(
            f"Unable to connect to PostgreSQL at {config.host}:{config.port}/{config.name}: {exc}"
        ) from exc
    finally:
        engine.dispose()
