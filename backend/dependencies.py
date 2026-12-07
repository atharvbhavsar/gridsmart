"""FastAPI dependency providers for service layer and API-key authorization."""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends, Request

from backend.services import ApiUnauthorizedError, GridSmartBackendService


def get_service(request: Request) -> GridSmartBackendService:
    """Retrieve initialized GridSmartBackendService from app state."""
    return request.app.state.service  # type: ignore[no-any-return]


ServiceDep = Annotated[GridSmartBackendService, Depends(get_service)]


def require_api_auth(request: Request) -> None:
    """Enforce optional API key authentication using constant-time verification."""
    service = get_service(request)
    sec = service.settings.security
    if not sec.require_api_key:
        return

    provided = request.headers.get(sec.api_key_header)
    expected = sec.api_key.get_secret_value() if sec.api_key else ""
    if not provided or not expected or not hmac.compare_digest(provided, expected):
        raise ApiUnauthorizedError("Missing or invalid API authentication key")
