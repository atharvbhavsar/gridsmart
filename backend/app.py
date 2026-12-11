"""FastAPI application factory wiring middleware, CORS allowlist, routers, and services."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.engine import Engine

from backend.config import ApiSettings, load_api_settings
from backend.middleware import (
    MaxRequestSizeMiddleware,
    RequestContextMiddleware,
    register_exception_handlers,
)
from backend.repositories import GridSmartRepository
from backend.routers import (
    data,
    devices,
    final_building,
    forecasts,
    metrics_reports,
    optimization,
    society,
    system,
)
from backend.services import GridSmartBackendService
from gridsmart.config import LoggingConfig, get_settings
from gridsmart.db import create_db_engine
from gridsmart.forecasting.engine import ForecastingEngine
from gridsmart.logging import configure_logging, get_logger

logger = get_logger("backend.app")


def create_app(
    *,
    api_settings: ApiSettings | None = None,
    engine: Engine | None = None,
    forecasting_engine: ForecastingEngine | None = None,
    load_default_forecasting_engine: bool = True,
) -> FastAPI:
    """Create and configure the GridSmart REST API application."""
    cfg = api_settings or load_api_settings()
    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=cfg.paths.log_file,
    )

    owns_engine = engine is None
    db_engine = engine if engine is not None else create_db_engine(get_settings().database)

    fc_engine = forecasting_engine
    if fc_engine is None and load_default_forecasting_engine:
        try:
            fc_engine = ForecastingEngine.from_config(cfg.paths.engine_config_yaml)
        except Exception as exc:
            logger.warning(
                "forecasting_engine_unavailable_at_startup",
                extra={"error": str(exc)},
            )
            fc_engine = None

    repo = GridSmartRepository(db_engine)
    service = GridSmartBackendService(
        settings=cfg,
        repository=repo,
        forecasting_engine=fc_engine,
    )

    @asynccontextmanager
    async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info("gridsmart_api_started", extra={"version": cfg.server.version})
        try:
            yield
        finally:
            service.shutdown()
            if owns_engine:
                db_engine.dispose()
            logger.info("gridsmart_api_stopped")

    app = FastAPI(
        title=cfg.server.title,
        version=cfg.server.version,
        description=(
            "GridSmart REST API connecting PostgreSQL energy data, deterministic 24-hour "
            "demand forecasting, peak demand risk detection, flexible device simulation, "
            "and PuLP/HiGHS MILP optimization."
        ),
        lifespan=_lifespan,
    )
    app.state.service = service

    app.add_middleware(
        MaxRequestSizeMiddleware,
        max_body_bytes=cfg.server.max_request_bytes,
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.server.cors_allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", cfg.security.api_key_header],
    )
    register_exception_handlers(app)

    app.include_router(system.router)
    app.include_router(data.router)
    app.include_router(forecasts.router)
    app.include_router(devices.router)
    app.include_router(optimization.router)
    app.include_router(metrics_reports.router)
    app.include_router(society.router)
    app.include_router(final_building.router)
    return app
