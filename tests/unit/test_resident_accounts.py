"""Tests for 200-flat resident authentication, access control, and resident dashboard data."""

from __future__ import annotations

import pandas as pd
import pytest
from backend.app import create_app
from backend.routers.final_building import get_final_service
from fastapi.testclient import TestClient


@pytest.mark.unit
def test_all_200_flats_login_and_access_control() -> None:
    svc = get_final_service()
    flats_df = pd.read_parquet(svc.cfg.paths.processed_dir / "flats_master.parquet")
    assert len(flats_df) == 200
    assert svc.auth_store.count_accounts() == 200

    client = TestClient(create_app())

    # Verify every single one of the 200 flats can independently log in
    tokens: dict[str, str] = {}
    for row in flats_df.to_dict(orient="records"):
        fno = str(row["Flat_Number"])
        resp = client.post(
            "/api/v1/final/auth/resident-login",
            json={"flat_number": fno, "password": "Resident@2026"},
        )
        assert resp.status_code == 200, f"Login failed for flat {fno}: {resp.text}"
        body = resp.json()
        assert body["authenticated"] is True
        assert body["role"] == "resident"
        assert body["flat_number"] == fno
        assert body["flat_id"] == str(row["Flat_ID"])
        tokens[fno] = body["session_token"]

    # Wrong password rejected
    bad = client.post(
        "/api/v1/final/auth/resident-login",
        json={"flat_number": "101", "password": "WrongPassword"},
    )
    assert bad.status_code == 401

    # Resident 101 can view their own profile and download their own PDF
    hdr_101 = {"Authorization": f"Bearer {tokens['101']}"}
    me_101 = client.get(
        "/api/v1/final/resident/me/profile?selected_date=2026-05-15&hour=19",
        headers=hdr_101,
    )
    assert me_101.status_code == 200
    data_101 = me_101.json()
    assert data_101["flat"]["flat_number"] == "101"
    assert "sanctioned_load_kw" in data_101["flat"]
    assert "maximum_allowed_load_kw" in data_101["flat"]
    assert "total_connected_load_kw" in data_101["flat"]
    assert len(data_101["historical_daily_series"]) > 0
    assert len(data_101["forecast_comparison"]["predictions"]) == 24

    pdf_101 = client.get(
        "/api/v1/final/resident/me/report.pdf?forecast_date=2026-05-15",
        headers=hdr_101,
    )
    assert pdf_101.status_code == 200
    assert pdf_101.content.startswith(b"%PDF")

    # Access control: Resident 101 cannot view Flat 102 or download Flat 102's PDF
    forbidden_flat = client.get(
        "/api/v1/final/flats/102?selected_date=2026-05-15&hour=19",
        headers=hdr_101,
    )
    assert forbidden_flat.status_code == 403

    forbidden_pdf = client.get(
        "/api/v1/final/reports/demand-forecast.pdf?scope=flat&target_id=102&forecast_date=2026-05-15",
        headers=hdr_101,
    )
    assert forbidden_pdf.status_code == 403

    # Admin login remains separate
    adm = client.post(
        "/api/v1/final/auth/login",
        json={"email": "admin@gridsmart.local", "password": "GridSmart@2026", "mode": "admin"},
    )
    assert adm.status_code == 200
    assert adm.json()["role"] == "admin"

    # When admin runs peak optimization, recommendations are persisted and visible to affected flats
    opt = client.post(
        "/api/v1/final/optimize",
        json={"forecast_date": "2026-05-15"},
    )
    assert opt.status_code == 200
    shifted = [r for r in opt.json()["device_recommendations"] if r.get("was_shifted")]
    assert len(shifted) > 0
    sample_flat = str(shifted[0]["flat_number"])
    me_sample = client.get(
        "/api/v1/final/resident/me/profile?selected_date=2026-05-15&hour=19",
        headers={"Authorization": f"Bearer {tokens[sample_flat]}"},
    )
    assert me_sample.status_code == 200
    sample_data = me_sample.json()
    assert len(sample_data["optimization_recommendations"]) > 0
    assert len(sample_data["previous_recommendations"]) > 0
