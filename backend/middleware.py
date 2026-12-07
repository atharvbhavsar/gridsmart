"""Request-ID correlation middleware, structured access logging, and exception mapping."""

from __future__ import annotations

import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from backend.schemas import ErrorResponse
from backend.services import (
    ApiConflictError,
    ApiNotFoundError,
    ApiTimeoutError,
    ApiTooManyRequestsError,
    ApiUnauthorizedError,
)
from gridsmart.exceptions import (
    ConfigurationError,
    DatabaseConnectionError,
    DataValidationError,
    ProcessingError,
)
from gridsmart.logging import get_logger

logger = get_logger("backend.middleware")


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


class MaxRequestSizeMiddleware(BaseHTTPMiddleware):
    """Reject oversized HTTP request bodies before JSON/Pydantic parsing."""

    def __init__(self, app: FastAPI, *, max_body_bytes: int = 2_097_152) -> None:
        super().__init__(app)
        self.max_body_bytes = max_body_bytes

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        content_len = request.headers.get("content-length")
        if content_len is not None:
            try:
                if int(content_len) > self.max_body_bytes:
                    return _error_response(
                        request,
                        status_code=413,
                        error_code="PAYLOAD_TOO_LARGE",
                        message=(
                            f"Request body exceeds maximum allowed size of "
                            f"{self.max_body_bytes} bytes"
                        ),
                    )
            except ValueError:
                return _error_response(
                    request,
                    status_code=400,
                    error_code="INVALID_CONTENT_LENGTH",
                    message="Malformed Content-Length header",
                )

        body = await request.body()
        if len(body) > self.max_body_bytes:
            return _error_response(
                request,
                status_code=413,
                error_code="PAYLOAD_TOO_LARGE",
                message=f"Request body exceeds maximum allowed size of {self.max_body_bytes} bytes",
            )
        return await call_next(request)


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach X-Request-ID, security headers, and structured access logs without secrets."""

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = req_id
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        response.headers["X-Request-ID"] = req_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        logger.info(
            "http_request",
            extra={
                "request_id": req_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "elapsed_ms": elapsed_ms,
            },
        )
        return response


def _error_response(
    request: Request,
    *,
    status_code: int,
    error_code: str,
    message: str,
    details: dict | None = None,
) -> JSONResponse:
    req_id = _request_id(request)
    payload = ErrorResponse(
        request_id=req_id,
        error_code=error_code,
        message=message,
        details=details or {},
    )
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers={"X-Request-ID": req_id},
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register uniform exception handlers across domain, validation, solver, and DB errors."""

    @app.exception_handler(RequestValidationError)
    async def handle_fastapi_validation(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            request,
            status_code=422,
            error_code="VALIDATION_ERROR",
            message="Request payload or query parameters failed validation",
            details={"errors": exc.errors()},
        )

    @app.exception_handler(DataValidationError)
    async def handle_domain_validation(request: Request, exc: DataValidationError) -> JSONResponse:
        return _error_response(
            request,
            status_code=422,
            error_code="DOMAIN_VALIDATION_ERROR",
            message=str(exc),
        )

    @app.exception_handler(ApiUnauthorizedError)
    async def handle_unauthorized(request: Request, exc: ApiUnauthorizedError) -> JSONResponse:
        return _error_response(
            request,
            status_code=401,
            error_code="UNAUTHORIZED",
            message=str(exc),
        )

    @app.exception_handler(ApiNotFoundError)
    async def handle_not_found(request: Request, exc: ApiNotFoundError) -> JSONResponse:
        return _error_response(
            request,
            status_code=404,
            error_code="NOT_FOUND",
            message=str(exc),
        )

    @app.exception_handler(ApiConflictError)
    async def handle_conflict(request: Request, exc: ApiConflictError) -> JSONResponse:
        return _error_response(
            request,
            status_code=409,
            error_code="CONFLICT",
            message=str(exc),
        )

    @app.exception_handler(ApiTooManyRequestsError)
    async def handle_too_many_requests(
        request: Request, exc: ApiTooManyRequestsError
    ) -> JSONResponse:
        return _error_response(
            request,
            status_code=429,
            error_code="QUEUE_CAPACITY_EXCEEDED",
            message=str(exc),
        )

    @app.exception_handler(ApiTimeoutError)
    async def handle_timeout(request: Request, exc: ApiTimeoutError) -> JSONResponse:
        return _error_response(
            request,
            status_code=504,
            error_code="SOLVER_TIMEOUT",
            message=str(exc),
        )

    @app.exception_handler(DatabaseConnectionError)
    async def handle_db_error(request: Request, exc: DatabaseConnectionError) -> JSONResponse:
        logger.error(
            "database_error",
            extra={"request_id": _request_id(request), "error": str(exc)},
        )
        return _error_response(
            request,
            status_code=503,
            error_code="DATABASE_UNAVAILABLE",
            message="Database operation failed; check PostgreSQL service status",
        )

    @app.exception_handler(ProcessingError)
    async def handle_processing_error(request: Request, exc: ProcessingError) -> JSONResponse:
        logger.error(
            "processing_error",
            extra={"request_id": _request_id(request), "error": str(exc)},
        )
        return _error_response(
            request,
            status_code=500,
            error_code="PROCESSING_ERROR",
            message=str(exc),
        )

    @app.exception_handler(ConfigurationError)
    async def handle_config_error(request: Request, exc: ConfigurationError) -> JSONResponse:
        logger.error(
            "configuration_error",
            extra={"request_id": _request_id(request), "error": str(exc)},
        )
        return _error_response(
            request,
            status_code=500,
            error_code="CONFIGURATION_ERROR",
            message="Server configuration error; inspect application logs",
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "unhandled_exception",
            extra={"request_id": _request_id(request), "error": str(exc)},
        )
        return _error_response(
            request,
            status_code=500,
            error_code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal server error occurred",
        )
