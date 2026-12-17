"""Real backend SMTP email notification service with strict recipient allowlist."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import smtplib
import uuid
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from gridsmart.final_building.config import FinalBuildingSettings

DEFAULT_ALLOWED_RECIPIENTS = [
    "atharvbhavsar99@gmail.com",
    "aq593715@gmail.com",
    "bhavsaratharv9@gmail.com",
]


def get_allowed_recipients(cfg: FinalBuildingSettings | None = None) -> list[str]:
    env_val = os.getenv("DEMO_ALLOWED_RECIPIENTS", "").strip()
    if env_val:
        return [e.strip().lower() for e in env_val.split(",") if e.strip()]
    base = cfg.email.allowed_recipients_default if cfg else DEFAULT_ALLOWED_RECIPIENTS
    return [e.strip().lower() for e in base]


def compose_recommendation_email(rec: dict[str, Any]) -> tuple[str, str]:
    """Build exact flat-specific recommendation subject & body without cost info."""
    flat_no = str(rec["flat_number"])
    app_name = str(rec["appliance_name"])
    orig_t = str(rec["original_time"])
    rec_t = str(rec["recommended_time"])
    dur_h = rec["required_duration_hours"]
    req_kwh = float(rec["required_energy_kwh"])

    subject = f"GridSmart – Appliance Scheduling Recommendation for Flat {flat_no}"
    body = (
        "Dear Resident,\n\n"
        "GridSmart has analyzed the residential building's predicted electricity demand.\n"
        "To help reduce peak electricity demand, "
        "the following appliance schedule is recommended:\n\n"
        f"Flat Number: {flat_no}\n"
        f"Appliance: {app_name}\n"
        f"Original Operating Time: {orig_t}\n"
        f"Recommended Operating Time: {rec_t}\n"
        f"Required Operating Duration: {dur_h} hours\n"
        f"Required Energy: {req_kwh:.2f} kWh\n\n"
        "Your appliance's required operating duration and energy consumption remain unchanged.\n"
        "This recommendation is generated from the GridSmart demonstration dataset.\n\n"
        "Regards,\n"
        "GridSmart Energy Management System\n"
    )
    return subject, body


def _load_env_map() -> dict[str, str]:
    env_file = Path(".env")
    if not env_file.is_file():
        return {}
    parsed: dict[str, str] = {}
    for line in env_file.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        parsed[k.strip()] = v.strip().strip('"').strip("'")
    return parsed


def _get_smtp_setting(key: str, default: str, dotenv_map: dict[str, str]) -> str:
    val = os.getenv(key)
    if val is not None:
        return val.strip()
    return dotenv_map.get(key, default).strip()


def _read_logs(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.exists():
        return []
    try:
        return json.loads(log_path.read_text(encoding="utf-8"))
    except Exception:
        return []


def _append_log(log_path: Path, entry: dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logs = _read_logs(log_path)
    logs.insert(0, entry)
    log_path.write_text(json.dumps(logs[:200], indent=2), encoding="utf-8")


def send_recommendation_email(
    *,
    recipient_email: str,
    recommendation: dict[str, Any],
    cfg: FinalBuildingSettings,
    allow_duplicate: bool = False,
) -> dict[str, Any]:
    """Validate allowlist, prevent duplicates, submit over SMTP if configured, and log."""
    log_path = cfg.paths.metadata_dir / "email_delivery_logs.json"
    norm_email = recipient_email.strip().lower()
    allowed = get_allowed_recipients(cfg)
    req_id = str(recommendation["request_id"])
    rec_time = str(recommendation["recommended_time"])
    subject, body = compose_recommendation_email(recommendation)

    # 1. Strict allowlist protection (reject dummy @example.com or unauthorized recipients)
    if norm_email not in allowed:
        entry = {
            "log_id": str(uuid.uuid4()),
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "recipient_email": recipient_email,
            "flat_number": recommendation["flat_number"],
            "appliance_name": recommendation["appliance_name"],
            "request_id": req_id,
            "subject": subject,
            "status": "rejected_unauthorized_recipient",
            "submitted_to_smtp": False,
            "delivery_confirmed": False,
            "detail": (
                f"Recipient '{recipient_email}' is not in the approved demonstration allowlist."
            ),
        }
        _append_log(log_path, entry)
        return entry

    # 2. Duplicate-send safeguard
    if not allow_duplicate:
        existing = _read_logs(log_path)
        for prev in existing:
            if (
                prev.get("recipient_email") == norm_email
                and prev.get("request_id") == req_id
                and prev.get("status") == "submitted_to_smtp"
                and prev.get("recommended_time") == rec_time
            ):
                return {
                    **prev,
                    "status": "duplicate_prevented",
                    "detail": (
                        "Duplicate send prevented: this exact recommendation was already "
                        f"submitted to {norm_email}."
                    ),
                }

    # 3. Read SMTP environment variables (falling back dynamically to local .env if present)
    dotenv_map = _load_env_map()
    smtp_host = _get_smtp_setting("SMTP_HOST", "smtp.gmail.com", dotenv_map)
    smtp_port = int(_get_smtp_setting("SMTP_PORT", "587", dotenv_map) or "587")
    smtp_user = _get_smtp_setting("SMTP_USERNAME", "", dotenv_map)
    smtp_pass = _get_smtp_setting("SMTP_APP_PASSWORD", "", dotenv_map)
    smtp_use_tls = _get_smtp_setting("SMTP_USE_TLS", "true", dotenv_map).lower() in (
        "true",
        "1",
        "yes",
    )
    smtp_from = _get_smtp_setting("SMTP_FROM_EMAIL", smtp_user, dotenv_map)

    if not smtp_user or not smtp_pass or "placeholder" in smtp_pass or "example.com" in smtp_user:
        entry = {
            "log_id": str(uuid.uuid4()),
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "recipient_email": norm_email,
            "flat_number": recommendation["flat_number"],
            "appliance_name": recommendation["appliance_name"],
            "request_id": req_id,
            "recommended_time": rec_time,
            "subject": subject,
            "status": "failed_missing_credentials",
            "submitted_to_smtp": False,
            "delivery_confirmed": False,
            "detail": (
                "Email integration blocker: SMTP_USERNAME and SMTP_APP_PASSWORD environment "
                "variables are not configured on the backend server. See .env.example."
            ),
        }
        _append_log(log_path, entry)
        return entry

    # 4. Real SMTP submission with retry safeguard
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp_from or smtp_user
    msg["To"] = norm_email
    msg.set_content(body)

    last_err = ""
    for _attempt in range(2):
        try:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                if smtp_use_tls:
                    server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            entry = {
                "log_id": str(uuid.uuid4()),
                "timestamp_utc": datetime.now(UTC).isoformat(),
                "recipient_email": norm_email,
                "flat_number": recommendation["flat_number"],
                "appliance_name": recommendation["appliance_name"],
                "request_id": req_id,
                "recommended_time": rec_time,
                "subject": subject,
                "status": "submitted_to_smtp",
                "submitted_to_smtp": True,
                "delivery_confirmed": False,
                "detail": (
                    f"Submitted to SMTP server {smtp_host}:{smtp_port} for {norm_email}. "
                    "(SMTP acceptance logged; end-user inbox delivery depends on mail server.)"
                ),
            }
            _append_log(log_path, entry)
            return entry
        except Exception as exc:
            last_err = str(exc)

    entry = {
        "log_id": str(uuid.uuid4()),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "recipient_email": norm_email,
        "flat_number": recommendation["flat_number"],
        "appliance_name": recommendation["appliance_name"],
        "request_id": req_id,
        "recommended_time": rec_time,
        "subject": subject,
        "status": "failed_smtp_error",
        "submitted_to_smtp": False,
        "delivery_confirmed": False,
        "detail": f"SMTP submission failed: {last_err}",
    }
    _append_log(log_path, entry)
    return entry


def _hhmm_to_12h(hhmm: str) -> str:
    if hhmm.strip() == "24:00":
        return "11:59 PM"
    h_str, m_str = hhmm.split(":")
    h = int(h_str) % 24
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m_str} {suffix}"


def format_readable_time_range(time_range: str) -> str:
    """Convert '18:00–20:00' or '23:00–01:00 (+1d)' to '6:00 PM – 8:00 PM'."""
    parts = [p.strip() for p in time_range.split(",") if p.strip()]
    formatted: list[str] = []
    for part in parts:
        next_day = "(+1d)" in part
        clean = part.replace("(+1d)", "").strip()
        m = re.match(r"^(\d{2}:\d{2})[–-](\d{2}:\d{2})$", clean)
        if not m:
            formatted.append(part)
            continue
        start_12 = _hhmm_to_12h(m.group(1))
        end_12 = _hhmm_to_12h(m.group(2))
        formatted.append(f"{start_12} – {end_12}{' (next day)' if next_day else ''}")
    return ", ".join(formatted) if formatted else time_range


def compose_flat_owner_email(
    *,
    flat_number: str,
    flat_recs: list[dict[str, Any]],
    forecast_date: str,
    is_dynamic_surge: bool = False,
) -> tuple[str, str, str]:
    """Build professional flat-specific text + highlighted HTML email for one flat."""
    shifted = [r for r in flat_recs if r.get("was_shifted")]
    first = (shifted or flat_recs)[0] if (shifted or flat_recs) else {}
    resident_name = str(first.get("resident_name", "Resident"))
    floor_no = first.get("floor_number", "")
    floor_lbl = f"Floor {floor_no} · " if floor_no != "" else ""

    subject = (
        "GridSmart – Updated Appliance Operating Schedule"
        if is_dynamic_surge
        else f"GridSmart – Schedule Update for Flat {flat_number} ({forecast_date})"
    )

    if not shifted:
        text_body = (
            f"Dear {resident_name} (Flat {flat_number}),\n\n"
            f"No appliance schedule changes are required for Flat {flat_number} "
            f"on {forecast_date}.\n\n"
            "Regards,\nGridSmart Energy Management System\n"
        )
        html_body = (
            '<!DOCTYPE html><html><body style="font-family:Arial,sans-serif;background:#f8fafc;'
            'padding:24px;color:#0f172a;">'
            '<div style="max-width:620px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;'
            'border-radius:10px;overflow:hidden;">'
            '<div style="background:#1d4ed8;color:#ffffff;padding:18px 24px;">'
            '<h2 style="margin:0;font-size:18px;">GridSmart — GreenView Residency</h2>'
            '<p style="margin:4px 0 0;font-size:13px;opacity:0.9;">'
            f"Flat {html.escape(flat_number)} "
            f"({html.escape(floor_lbl)}{html.escape(forecast_date)})</p></div>"
            '<div style="padding:22px 24px;font-size:14px;line-height:1.6;">'
            f"<p>Dear <strong>{html.escape(resident_name)}</strong>,</p>"
            "<p>No appliance schedule changes are required for "
            f"<strong>Flat {html.escape(flat_number)}</strong> "
            f"on <strong>{html.escape(forecast_date)}</strong>.</p>"
            '<p style="margin-top:20px;color:#475569;font-size:12px;">Regards,<br>'
            "<strong>GridSmart Energy Management System</strong></p></div></div></body></html>"
        )
        return subject, text_body, html_body

    if is_dynamic_surge:
        text_lines = [
            "Dear Resident,",
            "",
            (
                "An unexpected increase in electricity demand has been detected "
                "in GreenView Residency."
            ),
            (
                "GridSmart has performed dynamic peak optimization and recommends the following "
                "revised appliance operating schedule."
            ),
            "",
        ]
    else:
        text_lines = [
            f"Dear {resident_name} (Flat {flat_number}),",
            "",
            (
                f"GridSmart has analyzed electricity demand for GreenView Residency "
                f"on {forecast_date}."
            ),
            f"To reduce peak demand, please follow the updated schedule for Flat {flat_number}:",
            "",
        ]
    rows_html: list[str] = []
    for rec in shifted:
        app_name = str(rec["appliance_name"])
        orig_12 = format_readable_time_range(str(rec["original_time"]))
        earlier_raw = str(rec.get("earlier_optimized_time") or rec["original_time"])
        earlier_12 = format_readable_time_range(earlier_raw)
        rec_12 = format_readable_time_range(str(rec["recommended_time"]))
        dur_h = int(rec["required_duration_hours"])
        dur_lbl = "1 hour" if dur_h == 1 else f"{dur_h} hours"
        req_kwh = float(rec["required_energy_kwh"])

        if is_dynamic_surge:
            text_lines.extend(
                [
                    f"Flat Number: {flat_number}",
                    f"Appliance: {app_name}",
                    f"Original Operating Time: {orig_12}",
                    f"Earlier Optimized Time: {earlier_12}",
                    f"New Optimized Time: {rec_12}",
                    f"Required Operating Duration: {dur_lbl}",
                    f"Required Energy: {req_kwh:.2f} kWh",
                    "Reason: Unexpected increase in current building electricity demand.",
                    "",
                ]
            )
            mid_cell = f"Orig: {html.escape(orig_12)}<br>Earlier: {html.escape(earlier_12)}"
        else:
            text_lines.extend(
                [
                    f"  - Appliance: {app_name}",
                    f"    Scheduled Date: {forecast_date}",
                    f"    Original Time (Avoid Peak): {orig_12}",
                    f"    Recommended Time (Run Here): {rec_12}",
                    f"    Required Duration: {dur_lbl} | Energy: {req_kwh:.2f} kWh",
                    "",
                ]
            )
            mid_cell = html.escape(orig_12)

        rows_html.append(
            "<tr>"
            '<td style="padding:12px 10px;border-bottom:1px solid #e2e8f0;'
            'font-weight:600;color:#0f172a;">'
            f"{html.escape(app_name)}<br>"
            f'<span style="font-weight:400;font-size:12px;color:#64748b;">'
            f"{html.escape(dur_lbl)} · {req_kwh:.2f} kWh</span></td>"
            '<td style="padding:12px 10px;border-bottom:1px solid #e2e8f0;'
            'color:#dc2626;font-weight:600;font-size:13px;">'
            f"{mid_cell}</td>"
            '<td style="padding:12px 10px;border-bottom:1px solid #e2e8f0;'
            'font-weight:600;color:#059669;font-size:13px;">'
            f"{html.escape(forecast_date)} · {html.escape(rec_12)}</td>"
            "</tr>"
        )

    if is_dynamic_surge:
        text_lines.extend(
            [
                (
                    "We request you to follow the revised operating schedule to help reduce "
                    "upcoming peak electricity demand."
                ),
                (
                    "Your updated recommendation is also available in your "
                    "GridSmart resident dashboard."
                ),
                "",
                "Regards,",
                "GridSmart Energy Management System",
            ]
        )
    else:
        text_lines.extend(
            [
                "Your appliance operating duration and total energy consumption remain unchanged.",
                "",
                "Regards,",
                "GridSmart Energy Management System",
            ]
        )

    html_body = (
        '<!DOCTYPE html><html><body style="font-family:Arial,sans-serif;background:#ffffff;'
        'padding:24px;color:#0f172a;">'
        '<div style="max-width:640px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;'
        'border-top:3px solid #1d4ed8;border-radius:8px;overflow:hidden;">'
        '<div style="padding:20px 24px 14px;border-bottom:1px solid #e2e8f0;">'
        '<h2 style="margin:0;font-size:17px;color:#0f172a;">GridSmart — Schedule Update</h2>'
        f'<p style="margin:4px 0 0;font-size:13px;color:#64748b;">'
        f"GreenView Residency · Flat {html.escape(flat_number)} "
        f"({html.escape(floor_lbl)}{html.escape(forecast_date)})"
        "</p></div>"
        '<div style="padding:20px 24px;font-size:14px;line-height:1.55;">'
        f'<p style="margin-top:0;">Dear <strong>{html.escape(resident_name)}</strong>,</p>'
        "<p>Please follow the updated operating schedule for "
        f"<strong>Flat {html.escape(flat_number)}</strong> on "
        f"<strong>{html.escape(forecast_date)}</strong>:</p>"
        '<table style="width:100%;border-collapse:collapse;margin:16px 0;">'
        '<thead><tr style="border-bottom:2px solid #e2e8f0;text-align:left;font-size:12px;'
        'color:#64748b;">'
        '<th style="padding:8px 10px;">Appliance</th>'
        '<th style="padding:8px 10px;">Original Time (Avoid)</th>'
        '<th style="padding:8px 10px;">Recommended Date &amp; Time</th>'
        "</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table>"
        '<p style="font-size:12px;color:#64748b;margin-bottom:0;">'
        "Required operating duration and total energy consumption remain unchanged.</p>"
        '<p style="margin-top:18px;font-size:13px;color:#0f172a;">Regards,<br>'
        "<strong>GridSmart Energy Management System</strong></p>"
        "</div></div></body></html>"
    )
    return subject, "\n".join(text_lines), html_body


def compose_grouped_building_email(
    shifted_recs: list[dict[str, Any]],
    forecast_date: str,
) -> tuple[str, str]:
    """Compatibility helper: build flat-specific preview for the first shifted flat."""
    by_flat: dict[str, list[dict[str, Any]]] = {}
    for rec in shifted_recs:
        if rec.get("was_shifted"):
            by_flat.setdefault(str(rec["flat_number"]), []).append(rec)
    if not by_flat:
        subj, txt, _ = compose_flat_owner_email(
            flat_number="N/A", flat_recs=[], forecast_date=forecast_date
        )
        return subj, txt
    first_flat = sorted(by_flat.keys(), key=lambda x: (len(x), x))[0]
    subj, txt, _ = compose_flat_owner_email(
        flat_number=first_flat, flat_recs=by_flat[first_flat], forecast_date=forecast_date
    )
    return subj, txt


def _submit_smtp_email(
    *,
    norm_email: str,
    subject: str,
    text_body: str,
    html_body: str | None,
    flat_label: str,
    app_label: str,
    req_key: str,
    rec_time_label: str,
    cfg: FinalBuildingSettings,
    allow_duplicate: bool = False,
) -> dict[str, Any]:
    """Shared SMTP submission + allowlist + duplicate prevention helper."""
    log_path = cfg.paths.metadata_dir / "email_delivery_logs.json"
    allowed = get_allowed_recipients(cfg)
    if norm_email not in allowed:
        entry = {
            "log_id": str(uuid.uuid4()),
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "recipient_email": norm_email,
            "flat_number": flat_label,
            "appliance_name": app_label,
            "request_id": req_key,
            "recommended_time": rec_time_label,
            "subject": subject,
            "status": "rejected_unauthorized_recipient",
            "submitted_to_smtp": False,
            "delivery_confirmed": False,
            "detail": f"Recipient '{norm_email}' is not in the approved demonstration allowlist.",
        }
        _append_log(log_path, entry)
        return entry

    if not allow_duplicate:
        existing = _read_logs(log_path)
        dup = next(
            (
                prev
                for prev in existing
                if prev.get("recipient_email") == norm_email
                and prev.get("request_id") == req_key
                and prev.get("status") == "submitted_to_smtp"
            ),
            None,
        )
        if dup is not None:
            return {
                **dup,
                "status": "duplicate_prevented",
                "detail": (
                    f"Duplicate send prevented: Flat {flat_label} update was already "
                    f"submitted to {norm_email}."
                ),
            }

    dotenv_map = _load_env_map()
    smtp_host = _get_smtp_setting("SMTP_HOST", "smtp.gmail.com", dotenv_map)
    smtp_port = int(_get_smtp_setting("SMTP_PORT", "587", dotenv_map) or "587")
    smtp_user = _get_smtp_setting("SMTP_USERNAME", "", dotenv_map)
    smtp_pass = _get_smtp_setting("SMTP_APP_PASSWORD", "", dotenv_map)
    smtp_use_tls = _get_smtp_setting("SMTP_USE_TLS", "true", dotenv_map).lower() in (
        "true",
        "1",
        "yes",
    )
    smtp_from = _get_smtp_setting("SMTP_FROM_EMAIL", smtp_user, dotenv_map)
    creds_ok = bool(
        smtp_user
        and smtp_pass
        and "placeholder" not in smtp_pass
        and "example.com" not in smtp_user
    )

    if not creds_ok:
        entry = {
            "log_id": str(uuid.uuid4()),
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "recipient_email": norm_email,
            "flat_number": flat_label,
            "appliance_name": app_label,
            "request_id": req_key,
            "recommended_time": rec_time_label,
            "subject": subject,
            "status": "failed_missing_credentials",
            "submitted_to_smtp": False,
            "delivery_confirmed": False,
            "detail": (
                "Email integration blocker: SMTP_USERNAME and SMTP_APP_PASSWORD environment "
                "variables are not configured on the backend server. See .env.example."
            ),
        }
        _append_log(log_path, entry)
        return entry

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp_from or smtp_user
    msg["To"] = norm_email
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    last_err = ""
    sent_ok = False
    for _attempt in range(2):
        try:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                if smtp_use_tls:
                    server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            sent_ok = True
            break
        except Exception as exc:
            last_err = str(exc)

    if sent_ok:
        entry = {
            "log_id": str(uuid.uuid4()),
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "recipient_email": norm_email,
            "flat_number": flat_label,
            "appliance_name": app_label,
            "request_id": req_key,
            "recommended_time": rec_time_label,
            "subject": subject,
            "status": "submitted_to_smtp",
            "submitted_to_smtp": True,
            "delivery_confirmed": False,
            "detail": (
                f"Sent Flat {flat_label} schedule email to {norm_email} "
                f"via {smtp_host}:{smtp_port}."
            ),
        }
    else:
        entry = {
            "log_id": str(uuid.uuid4()),
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "recipient_email": norm_email,
            "flat_number": flat_label,
            "appliance_name": app_label,
            "request_id": req_key,
            "recommended_time": rec_time_label,
            "subject": subject,
            "status": "failed_smtp_error",
            "submitted_to_smtp": False,
            "delivery_confirmed": False,
            "detail": f"SMTP submission failed for {norm_email}: {last_err}",
        }
    _append_log(log_path, entry)
    return entry


def send_notifications_to_all(
    *,
    shifted_recs: list[dict[str, Any]],
    forecast_date: str,
    optimization_id: str,
    cfg: FinalBuildingSettings,
    flat_assignments: dict[str, str] | None = None,
    allow_duplicate: bool = False,
    is_dynamic_surge: bool = False,
) -> dict[str, Any]:
    """Send each approved demo recipient ONLY their assigned flat's HTML schedule email."""
    recipients = get_allowed_recipients(cfg)
    by_flat: dict[str, list[dict[str, Any]]] = {}
    for rec in shifted_recs:
        if rec.get("was_shifted"):
            by_flat.setdefault(str(rec["flat_number"]), []).append(rec)

    sorted_flats = sorted(by_flat.keys(), key=lambda x: (len(x), x))
    assignments: dict[str, str] = {}
    for idx, email_addr in enumerate(recipients):
        chosen = (flat_assignments or {}).get(email_addr)
        if chosen and chosen in by_flat:
            assignments[email_addr] = chosen
        elif sorted_flats:
            assignments[email_addr] = sorted_flats[idx % len(sorted_flats)]
        else:
            assignments[email_addr] = "N/A"

    results: list[dict[str, Any]] = []
    sent_count = 0
    dup_count = 0
    failed_count = 0
    first_subj = ""
    first_html = ""
    first_text = ""

    for norm_email in recipients:
        flat_no = assignments[norm_email]
        flat_recs = by_flat.get(flat_no, [])
        subj, txt, htm = compose_flat_owner_email(
            flat_number=flat_no,
            flat_recs=flat_recs,
            forecast_date=forecast_date,
            is_dynamic_surge=is_dynamic_surge,
        )
        if not first_subj:
            first_subj, first_text, first_html = subj, txt, htm
        digest = hashlib.sha256(txt.encode("utf-8")).hexdigest()[:12]
        req_key = f"{optimization_id}:{flat_no}:{digest}"
        res = _submit_smtp_email(
            norm_email=norm_email,
            subject=subj,
            text_body=txt,
            html_body=htm,
            flat_label=flat_no,
            app_label=", ".join(str(r["appliance_name"]) for r in flat_recs) or "None",
            req_key=req_key,
            rec_time_label=forecast_date,
            cfg=cfg,
            allow_duplicate=allow_duplicate,
        )
        if res["status"] == "submitted_to_smtp":
            sent_count += 1
        elif res["status"] == "duplicate_prevented":
            dup_count += 1
        else:
            failed_count += 1
        results.append(res)

    overall_status = (
        "submitted_to_smtp"
        if sent_count > 0 and failed_count == 0
        else (
            "duplicate_prevented"
            if dup_count == len(recipients)
            else (
                "partial_failure"
                if sent_count > 0
                else results[0]["status"]
                if results
                else "no_recipients"
            )
        )
    )

    return {
        "status": overall_status,
        "recipients_targeted": len(recipients),
        "sent_count": sent_count,
        "duplicate_count": dup_count,
        "failed_count": failed_count,
        "flat_assignments": assignments,
        "subject": first_subj,
        "body_preview": first_text,
        "html_preview": first_html,
        "results": results,
    }
