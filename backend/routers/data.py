"""Dataset metadata and historical electricity demand query endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from backend.dependencies import ServiceDep, require_api_auth
from backend.schemas import DatasetListResponse, HistoryListResponse

router = APIRouter(
    prefix="/api/v1",
    tags=["Datasets & History"],
    dependencies=[Depends(require_api_auth)],
)


@router.get("/datasets", response_model=DatasetListResponse, summary="List ingested datasets")
def list_datasets(
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DatasetListResponse:
    """Return paginated dataset provenance records."""
    return service.list_datasets(limit=limit, offset=offset)


@router.get(
    "/history",
    response_model=HistoryListResponse,
    summary="Query historical hourly community electricity readings",
)
def get_history(
    service: ServiceDep,
    dataset_id: Annotated[str | None, Query()] = None,
    start_timestamp: Annotated[datetime | None, Query()] = None,
    end_timestamp: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=2000)] = 168,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> HistoryListResponse:
    """Return chronological historical hourly load observations with time-range & pagination."""
    return service.get_history(
        dataset_id=dataset_id,
        start_timestamp=start_timestamp,
        end_timestamp=end_timestamp,
        limit=limit,
        offset=offset,
    )
