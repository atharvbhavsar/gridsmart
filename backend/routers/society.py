"""FastAPI router for GreenView Residency (200-flat demonstration society, Environment B)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from gridsmart.society.milp_society import OptimizationMode
from gridsmart.society.service import SocietyService

router = APIRouter(prefix="/api/v1/society", tags=["society-demo"])

_society_service = SocietyService()


def get_society_service() -> SocietyService:
    return _society_service


class SocietyForecastRequest(BaseModel):
    scope: str = "society"
    target_id: str | None = None
    forecast_date: str = "2026-05-15"


class SocietyOptimizeRequest(BaseModel):
    forecast_date: str = "2026-05-15"
    mode: OptimizationMode = "balanced"
    allowed_buildings: list[str] | None = None
    allowed_categories: list[str] | None = None
    grid_capacity_kw: float | None = None
    building_capacity_kw: float | None = None


@router.get("/overview")
def society_overview(selected_date: str | None = Query(default=None)) -> dict:
    try:
        return _society_service.get_overview(selected_date=selected_date)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/flats")
def society_flats(
    building: str | None = Query(default=None),
    floor: int | None = Query(default=None),
    flat_type: str | None = Query(default=None),
    participation: bool | None = Query(default=None),
    search: str | None = Query(default=None),
) -> dict:
    return _society_service.list_flats(
        building=building,
        floor=floor,
        flat_type=flat_type,
        participation=participation,
        search=search,
    )


@router.get("/flats/{flat_id}")
def society_flat_profile(flat_id: str) -> dict:
    try:
        return _society_service.get_flat_profile(flat_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/forecasts")
def society_forecast(req: SocietyForecastRequest) -> dict:
    return _society_service.generate_forecast(
        scope=req.scope,
        target_id=req.target_id,
        forecast_date=req.forecast_date,
    )


@router.get("/model-performance")
def society_model_performance() -> dict:
    return _society_service.get_model_performance()


@router.post("/optimize")
def society_optimize(req: SocietyOptimizeRequest) -> dict:
    return _society_service.optimize_society(
        forecast_date=req.forecast_date,
        mode=req.mode,
        allowed_buildings=req.allowed_buildings,
        allowed_categories=req.allowed_categories,
        grid_capacity_kw=req.grid_capacity_kw,
        building_capacity_kw=req.building_capacity_kw,
    )


@router.get("/reports")
def society_reports() -> dict:
    return _society_service.get_reports_summary()


@router.get("/reports/{report_id}/download")
def society_report_download(
    report_id: str,
    fmt: str = Query(default="csv", pattern="^(csv|xlsx)$"),
) -> Response:
    try:
        content, media_type, filename = _society_service.build_download_bytes(report_id, fmt=fmt)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
