"""FastAPI router for GridSmart Final 200-Flat Single-Building System."""

from __future__ import annotations

import asyncio
import hmac
import os

from fastapi import APIRouter, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from pydantic import BaseModel

from gridsmart.final_building.service import FinalBuildingService

router = APIRouter(prefix="/api/v1/final", tags=["final-building"])
_svc = FinalBuildingService()


def get_final_service() -> FinalBuildingService:
    return _svc


def _get_optional_session(authorization: str | None = Header(default=None)) -> dict | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return _svc.auth_store.verify_session_token(token.strip())


def _require_resident_session(
    authorization: str | None = Header(default=None),
) -> dict:
    session = _get_optional_session(authorization)
    if not session or session.get("role") != "resident" or not session.get("flat_id"):
        raise HTTPException(status_code=401, detail="Resident authentication required.")
    return session


def _assert_flat_access(session: dict | None, flat_id_or_num: str) -> None:
    if session and session.get("role") == "resident":
        allowed = {
            str(session.get("flat_id", "")).lower(),
            str(session.get("flat_number", "")).lower(),
        }
        if flat_id_or_num.strip().lower() not in allowed:
            raise HTTPException(
                status_code=403,
                detail="Access denied: residents can only view their own flat.",
            )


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
    authorization: str | None = Header(default=None),
) -> dict:
    session = _get_optional_session(authorization)
    _assert_flat_access(session, flat_id)
    try:
        return _svc.get_flat_profile(flat_id, selected_date=selected_date, hour=hour)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/resident/me/profile")
def resident_my_profile(
    selected_date: str = Query(default="2026-05-15"),
    hour: int = Query(default=19, ge=0, le=23),
    authorization: str | None = Header(default=None),
) -> dict:
    session = _require_resident_session(authorization)
    try:
        return _svc.get_flat_profile(
            str(session["flat_id"]), selected_date=selected_date, hour=hour
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class ResidentProfileUpdateRequest(BaseModel):
    resident_name: str
    resident_phone_number: str
    resident_email_id: str
    occupants: int = 2


@router.patch("/resident/me/profile")
def update_resident_my_profile(
    req: ResidentProfileUpdateRequest,
    authorization: str | None = Header(default=None),
) -> dict:
    session = _require_resident_session(authorization)
    try:
        updated = _svc.update_resident_profile(
            str(session["flat_id"]),
            resident_name=req.resident_name,
            resident_phone_number=req.resident_phone_number,
            resident_email_id=req.resident_email_id,
            occupants=req.occupants,
        )
        return {"status": "updated", "profile": updated}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class ApplianceOverrideItem(BaseModel):
    device_id: str
    quantity: int = 1
    rated_power_kw: float = 0.5
    typical_operating_hours: float = 1.0
    is_flexible: bool = False


class ResidentAppliancesUpdateRequest(BaseModel):
    appliances: list[ApplianceOverrideItem]


@router.patch("/resident/me/appliances")
def update_resident_my_appliances(
    req: ResidentAppliancesUpdateRequest,
    authorization: str | None = Header(default=None),
) -> dict:
    session = _require_resident_session(authorization)
    updated = _svc.update_resident_appliances(
        str(session["flat_id"]),
        [a.model_dump() for a in req.appliances],
    )
    return {"status": "updated", "appliances": updated}


@router.get("/resident/me/report.pdf")
def resident_my_report_pdf(
    forecast_date: str = Query(default="2026-05-15"),
    authorization: str | None = Header(default=None),
) -> Response:
    session = _require_resident_session(authorization)
    try:
        pdf_bytes, fname = _svc.export_demand_forecast_pdf(
            scope="flat",
            target_id=str(session["flat_id"]),
            forecast_date=forecast_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/forecasts")
def forecast(req: FinalForecastRequest) -> dict:
    try:
        return _svc.generate_forecast(
            scope=req.scope,
            target_id=req.target_id,
            forecast_date=req.forecast_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/model-performance")
def model_performance(flat_id: str | None = Query(default=None)) -> dict:
    return _svc.get_model_performance(flat_id=flat_id)


@router.post("/optimize")
def optimize(req: FinalOptimizeRequest) -> dict:
    try:
        return _svc.optimize_building(
            forecast_date=req.forecast_date,
            allowed_floors=req.allowed_floors,
            allowed_categories=req.allowed_categories,
            flexibility_level=req.flexibility_level,
            custom_flexibility_pct=req.custom_flexibility_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
    authorization: str | None = Header(default=None),
) -> Response:
    session = _get_optional_session(authorization)
    if session and session.get("role") == "resident":
        if scope != "flat" or not target_id:
            raise HTTPException(
                status_code=403,
                detail="Access denied: residents can only download their own flat report.",
            )
        _assert_flat_access(session, target_id)
    try:
        pdf_bytes, fname = _svc.export_demand_forecast_pdf(
            scope=scope, target_id=target_id, forecast_date=forecast_date
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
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


class FinalLoginRequest(BaseModel):
    email: str
    password: str
    mode: str = "auto"


class ResidentLoginRequest(BaseModel):
    flat_number: str
    password: str


def _issue_admin_session(email: str) -> dict:
    token = _svc.auth_store.create_session_token(
        role="admin",
        email=email,
        resident_name="Administrator",
    )
    return {
        "authenticated": True,
        "email": email,
        "role": "admin",
        "flat_id": None,
        "flat_number": None,
        "resident_name": "Administrator",
        "session_token": token,
    }


def _issue_resident_session(res: dict) -> dict:
    token = _svc.auth_store.create_session_token(
        role="resident",
        email=res["email"],
        resident_name=res["resident_name"],
        flat_id=res["flat_id"],
        flat_number=res["flat_number"],
    )
    return {
        "authenticated": True,
        "email": res["email"],
        "role": "resident",
        "flat_id": res["flat_id"],
        "flat_number": res["flat_number"],
        "resident_name": res["resident_name"],
        "session_token": token,
    }


@router.post("/auth/resident-login")
def resident_login(req: ResidentLoginRequest) -> dict:
    res = _svc.auth_store.authenticate_resident(req.flat_number, req.password)
    if res:
        return _issue_resident_session(res)
    raise HTTPException(
        status_code=401,
        detail="Invalid flat number or password.",
    )


@router.post("/auth/login")
def final_login(req: FinalLoginRequest) -> dict:
    expected_email = os.getenv("GRIDSMART_ADMIN_EMAIL", "admin@gridsmart.local").strip().lower()
    expected_pw = os.getenv("GRIDSMART_ADMIN_PASSWORD", "GridSmart@2026")
    given = req.email.strip()
    given_lower = given.lower()
    mode = req.mode.strip().lower()

    if (
        mode in ("auto", "admin")
        and given_lower in (expected_email, "admin")
        and hmac.compare_digest(req.password, expected_pw)
    ):
        return _issue_admin_session(expected_email)

    if mode in ("auto", "resident"):
        res = _svc.auth_store.authenticate_resident(given, req.password)
        if res:
            return _issue_resident_session(res)

    raise HTTPException(
        status_code=401,
        detail="Invalid credentials. Please check your login and password.",
    )


class LiveContextRequest(BaseModel):
    sim_date: str = "2026-05-15"
    sim_hour: int = 19


@router.get("/live/snapshot")
def live_snapshot() -> dict:
    mgr = _svc.realtime
    if mgr.latest_snapshot is None:
        return mgr.step_tick()
    return mgr.latest_snapshot


@router.get("/live/meters/{flat_id}")
def live_meter_detail(flat_id: str) -> dict:
    mgr = _svc.realtime
    if not mgr.latest_flat_readings:
        mgr.step_tick()
    reading = mgr.latest_flat_readings.get(flat_id)
    if reading is None:
        for r in mgr.latest_flat_readings.values():
            if str(r.get("flat_number")) == flat_id:
                reading = r
                break
    if reading is None:
        raise HTTPException(status_code=404, detail=f"Virtual meter not found: {flat_id}")
    return reading


@router.post("/live/start")
def live_start() -> dict:
    mgr = _svc.realtime
    if mgr.latest_snapshot is None:
        mgr.step_tick()
    return mgr.start()


@router.post("/live/stop")
def live_stop() -> dict:
    return _svc.realtime.stop()


@router.post("/live/surge")
def live_surge(duration_ticks: int = Query(default=6, ge=2, le=30)) -> dict:
    mgr = _svc.realtime
    mgr.start()
    return mgr.trigger_unexpected_surge(duration_ticks=duration_ticks)


@router.post("/live/lower-demand")
def live_lower_demand(duration_ticks: int = Query(default=4, ge=1, le=20)) -> dict:
    mgr = _svc.realtime
    mgr.start()
    return mgr.trigger_lower_demand_demo(duration_ticks=duration_ticks)


class LiveForecastSelectionRequest(BaseModel):
    reference_date: str
    target_date: str


@router.get("/live/availability")
def live_availability(selected_date: str | None = Query(default=None)) -> dict:
    return _svc.realtime.get_availability(selected_date=selected_date)


@router.post("/live/forecast-selection")
def live_forecast_selection(req: LiveForecastSelectionRequest) -> dict:
    return _svc.realtime.set_forecast_selection(req.reference_date, req.target_date)


@router.post("/live/context")
def live_set_context(req: LiveContextRequest) -> dict:
    mgr = _svc.realtime
    mgr.sim_date = req.sim_date
    mgr.sim_hour = max(0, min(23, int(req.sim_hour)))
    return mgr.step_tick()


@router.websocket("/ws/live")
async def ws_live_monitoring(websocket: WebSocket) -> None:
    await websocket.accept()
    mgr = _svc.realtime
    mgr.start()
    try:
        while True:
            snap = mgr.latest_snapshot or mgr.step_tick()
            await websocket.send_json(snap)
            await asyncio.sleep(mgr.interval_seconds)
    except WebSocketDisconnect:
        return
    except Exception:
        return


@router.websocket("/ws/resident-live")
async def ws_resident_live(websocket: WebSocket, token: str = Query(...)) -> None:
    session = _svc.auth_store.verify_session_token(token)
    if not session or session.get("role") != "resident" or not session.get("flat_id"):
        await websocket.close(code=4401)
        return
    await websocket.accept()
    flat_id = str(session["flat_id"])
    mgr = _svc.realtime
    mgr.start()
    try:
        while True:
            payload = mgr.get_resident_live_payload(flat_id)
            await websocket.send_json(payload)
            await asyncio.sleep(mgr.interval_seconds)
    except WebSocketDisconnect:
        return
    except Exception:
        return
