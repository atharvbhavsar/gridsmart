"""FastAPI router for GridSmart Final 200-Flat Single-Building System."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from gridsmart.final_building.service import FinalBuildingService

router = APIRouter(prefix="/api/v1/final", tags=["final-building"])
_svc = FinalBuildingService()


def get_final_service() -> FinalBuildingService:
    return _svc


class FinalForecastRequest(BaseModel):
    scope: str = "building"
    target_id: str | None = None
    forecast_date: str = "2026-05-15"


class FinalOptimizeRequest(BaseModel):
    forecast_date: str = "2026-05-15"
    allowed_floors: list[int] | None = None
    allowed_categories: list[str] | None = None
    flexibility_level: str = "default"
    custom_flexibility_pct: float | None = None


class FinalSendAllEmailRequest(BaseModel):
    flat_assignments: dict[str, str] | None = None
    allow_duplicate: bool = False


class FinalSendFlatEmailRequest(BaseModel):
    flat_number: str
    recipient_email: str
    allow_duplicate: bool = False


class FinalEmailRequest(BaseModel):
    request_id: str
    recipient_email: str
    allow_duplicate: bool = False


@router.get("/building-grid")
def building_grid(
    selected_date: str = Query(default="2026-05-15"),
    hour: int = Query(default=19, ge=0, le=23),
    mode: str = Query(default="actual"),
    floor: int | None = Query(default=None, ge=1, le=20),
    status_filter: str | None = Query(default=None),
    schedule_change_only: bool = Query(default=False),
    high_demand_only: bool = Query(default=False),
    search: str | None = Query(default=None),
) -> dict:
    try:
        return _svc.get_building_grid(
            selected_date=selected_date,
            hour=hour,
            mode=mode,
            floor=floor,
            status_filter=status_filter,
            schedule_change_only=schedule_change_only,
            high_demand_only=high_demand_only,
            search=search,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/flats")
def list_flats(
    search: str | None = Query(default=None),
    floor: int | None = Query(default=None),
    schedule_change_only: bool = Query(default=False),
) -> dict:
    return _svc.list_flats(search=search, floor=floor, schedule_change_only=schedule_change_only)


@router.get("/flats/{flat_id}")
def flat_profile(
    flat_id: str,
    selected_date: str = Query(default="2026-05-15"),
    hour: int = Query(default=19, ge=0, le=23),
) -> dict:
    try:
        return _svc.get_flat_profile(flat_id, selected_date=selected_date, hour=hour)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/forecasts")
def forecast(req: FinalForecastRequest) -> dict:
    try:
        return _svc.generate_forecast(
            scope=req.scope,
            target_id=req.target_id,
            forecast_date=req.forecast_date,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/model-performance")
def model_performance(flat_id: str | None = Query(default=None)) -> dict:
    return _svc.get_model_performance(flat_id=flat_id)


@router.post("/optimize")
def optimize(req: FinalOptimizeRequest) -> dict:
    return _svc.optimize_building(
        forecast_date=req.forecast_date,
        allowed_floors=req.allowed_floors,
        allowed_categories=req.allowed_categories,
        flexibility_level=req.flexibility_level,
        custom_flexibility_pct=req.custom_flexibility_pct,
    )


@router.get("/email/preview-all")
def email_preview_all(flat_number: str | None = Query(default=None)) -> dict:
    return _svc.preview_all_notifications(flat_number=flat_number)


@router.post("/email/send-all")
def email_send_all(req: FinalSendAllEmailRequest) -> dict:
    return _svc.send_all_notifications(
        flat_assignments=req.flat_assignments, allow_duplicate=req.allow_duplicate
    )


@router.post("/email/send-flat")
def email_send_flat(req: FinalSendFlatEmailRequest) -> dict:
    res = _svc.send_flat_owner_email(
        flat_number=req.flat_number,
        recipient_email=req.recipient_email,
        allow_duplicate=req.allow_duplicate,
    )
    if res["status"] == "rejected_unauthorized_recipient":
        raise HTTPException(status_code=403, detail=res["detail"])
    return res


@router.get("/reports/flexible-devices.pdf")
def download_flexible_devices_pdf(forecast_date: str | None = Query(default=None)) -> Response:
    pdf_bytes, fname = _svc.export_flexible_devices_pdf(forecast_date=forecast_date)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/reports/demand-forecast.pdf")
def download_demand_forecast_pdf(
    scope: str = Query(default="building"),
    target_id: str | None = Query(default=None),
    forecast_date: str = Query(default="2026-05-15"),
) -> Response:
    try:
        pdf_bytes, fname = _svc.export_demand_forecast_pdf(
            scope=scope, target_id=target_id, forecast_date=forecast_date
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/email/preview")
def email_preview(request_id: str = Query(...)) -> dict:
    return _svc.preview_email(request_id)


@router.post("/email/send")
def email_send(req: FinalEmailRequest) -> dict:
    res = _svc.send_email(
        request_id=req.request_id,
        recipient_email=req.recipient_email,
        allow_duplicate=req.allow_duplicate,
    )
    if res["status"] == "rejected_unauthorized_recipient":
        raise HTTPException(status_code=403, detail=res["detail"])
    return res


@router.get("/email/logs")
def email_logs() -> dict:
    return {"logs": _svc.get_email_logs()}


@router.get("/reports/{report_id}/download")
def report_download(
    report_id: str, fmt: str = Query(default="csv", pattern="^(csv|xlsx)$")
) -> Response:
    try:
        content, media, fname = _svc.export_report(report_id, fmt=fmt)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )
