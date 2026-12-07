"""CRUD endpoints for registered simulated flexible electrical devices."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from backend.dependencies import ServiceDep, require_api_auth
from backend.schemas import (
    DeviceCreateRequest,
    DeviceListResponse,
    DeviceResponse,
    DeviceUpdateRequest,
)

router = APIRouter(
    prefix="/api/v1/devices",
    tags=["Flexible Devices"],
    dependencies=[Depends(require_api_auth)],
)


@router.get("", response_model=DeviceListResponse, summary="List registered simulated devices")
def list_devices(
    service: ServiceDep,
    dataset_id: Annotated[str | None, Query()] = None,
    device_type: Annotated[str | None, Query()] = None,
    enabled: Annotated[bool | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DeviceListResponse:
    """Return paginated simulated flexible devices with optional type/enabled filters."""
    return service.list_devices(
        dataset_id=dataset_id,
        device_type=device_type,
        enabled=enabled,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=DeviceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new simulated flexible electrical device",
)
def create_device(req: DeviceCreateRequest, service: ServiceDep) -> DeviceResponse:
    """Validate operational constraints and register a flexible device in DB."""
    return service.create_device(req)


@router.patch(
    "/{device_id}",
    response_model=DeviceResponse,
    summary="Update parameters or enable/disable an existing flexible device",
)
def update_device(
    device_id: str,
    req: DeviceUpdateRequest,
    service: ServiceDep,
) -> DeviceResponse:
    """Re-validate combined device constraints and update device configuration."""
    return service.update_device(device_id, req)


@router.delete(
    "/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a registered flexible device",
)
def delete_device(device_id: str, service: ServiceDep) -> Response:
    """Delete registered device by identifier."""
    service.delete_device(device_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
