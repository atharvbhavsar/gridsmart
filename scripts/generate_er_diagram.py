"""Render a publication-grade ER Diagram PNG for GridSmart (GreenView Residency)."""

from __future__ import annotations

from pathlib import Path

import matplotlib.patches as patches
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
OUT_PNG = ROOT / "reports" / "final_building" / "er_diagram.png"


def draw_entity(
    ax: plt.Axes,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    fields: list[tuple[str, str]],
    header_color: str = "#075985",
    body_color: str = "#FFFFFF",
) -> dict[str, tuple[float, float]]:
    box = patches.FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.04,rounding_size=0.14",
        linewidth=1.5,
        edgecolor=header_color,
        facecolor=body_color,
        zorder=2,
    )
    ax.add_patch(box)

    hdr_h = 0.46
    hdr = patches.FancyBboxPatch(
        (x, y + h - hdr_h),
        w,
        hdr_h,
        boxstyle="round,pad=0.04,rounding_size=0.12",
        linewidth=0,
        facecolor=header_color,
        zorder=3,
    )
    ax.add_patch(hdr)

    ax.text(
        x + w / 2,
        y + h - hdr_h / 2,
        title,
        ha="center",
        va="center",
        fontsize=9.5,
        fontweight="bold",
        color="#FFFFFF",
        zorder=4,
    )

    top_y = y + h - hdr_h - 0.14
    step = (h - hdr_h - 0.22) / max(1, len(fields))
    for i, (key_tag, col_name) in enumerate(fields):
        fy = top_y - i * step
        if key_tag:
            badge_col = "#059669" if "PK" in key_tag else ("#0369A1" if "FK" in key_tag else "#64748B")
            ax.text(
                x + 0.14,
                fy,
                key_tag,
                ha="left",
                va="top",
                fontsize=7.3,
                fontweight="bold",
                color=badge_col,
                zorder=4,
            )
            ax.text(
                x + 0.72,
                fy,
                col_name,
                ha="left",
                va="top",
                fontsize=7.6,
                color="#0F172A",
                zorder=4,
            )
        else:
            ax.text(
                x + 0.16,
                fy,
                col_name,
                ha="left",
                va="top",
                fontsize=7.5,
                color="#334155",
                zorder=4,
            )

    return {
        "top": (x + w / 2, y + h + 0.04),
        "bottom": (x + w / 2, y - 0.04),
        "left": (x - 0.04, y + h / 2),
        "right": (x + w + 0.04, y + h / 2),
    }


def connect(
    ax: plt.Axes,
    p1: tuple[float, float],
    p2: tuple[float, float],
    label: str,
    card1: str = "1",
    card2: str = "N",
    rad: float = 0.0,
    lx_off: float = 0.0,
    ly_off: float = 0.14,
) -> None:
    ax.annotate(
        "",
        xy=p2,
        xytext=p1,
        arrowprops=dict(
            arrowstyle="-|>,head_width=0.25,head_length=0.35",
            lw=1.4,
            color="#475569",
            connectionstyle=f"arc3,rad={rad}",
        ),
        zorder=1,
    )
    mx = (p1[0] + p2[0]) / 2 + lx_off
    my = (p1[1] + p2[1]) / 2 + ly_off
    ax.text(
        mx,
        my,
        f"{label}  ({card1}:{card2})",
        ha="center",
        va="center",
        fontsize=7.5,
        fontweight="bold",
        color="#075985",
        bbox=dict(boxstyle="round,pad=0.18", facecolor="#F0F9FF", edgecolor="#BAE6FD", lw=0.8),
        zorder=5,
    )


def main() -> None:
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(15, 9.6), dpi=240)
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 10.2)
    ax.axis("off")
    fig.patch.set_facecolor("#F8FAFC")

    ax.text(
        8.0,
        9.82,
        "GridSmart — Entity-Relationship (ER) Diagram (GreenView Residency, 200 Flats)",
        ha="center",
        va="center",
        fontsize=15,
        fontweight="bold",
        color="#0F172A",
    )
    ax.text(
        8.0,
        9.46,
        "Schema Sources: src/gridsmart/final_building/db_models.py & data/final_building/processed/*.parquet",
        ha="center",
        va="center",
        fontsize=9.2,
        color="#475569",
    )

    flats = draw_entity(
        ax,
        0.5,
        5.1,
        3.5,
        3.9,
        "FLATS_MASTER",
        [
            ("PK", "Flat_ID (str)"),
            ("UK", "Flat_Number (101–2010)"),
            ("", "Building_Name, Floor_Number"),
            ("", "Flat_Type, House_Area_sqft"),
            ("", "Number_of_Occupants"),
            ("", "Resident_Name, Phone, Email"),
            ("", "Meter_ID, Sanctioned_Load_kW"),
            ("", "Maximum_Allowed_Load_kW"),
            ("", "Total_Connected_Load_kW"),
        ],
        header_color="#075985",
    )

    apps = draw_entity(
        ax,
        5.8,
        5.5,
        3.7,
        3.5,
        "APPLIANCES_MASTER",
        [
            ("PK", "Device_ID (str)"),
            ("FK", "Flat_ID -> FLATS_MASTER"),
            ("", "Flat_Number, Appliance_Name"),
            ("", "Appliance_Category, Quantity"),
            ("", "Rated_Power_kW"),
            ("", "Typical_Operating_Power_kW"),
            ("", "Typical_Daily_Energy_kWh"),
            ("", "Is_Flexible, Is_Interruptible"),
        ],
        header_color="#0369A1",
    )

    reqs = draw_entity(
        ax,
        11.4,
        5.2,
        4.0,
        3.8,
        "FLEXIBLE_REQUESTS",
        [
            ("PK", "Request_ID (str)"),
            ("FK", "Flat_ID -> FLATS_MASTER"),
            ("FK", "Device_ID -> APPLIANCES_MASTER"),
            ("", "Request_Date, Appliance_Name"),
            ("", "Original_Start / End_Timestamp"),
            ("", "Required_Duration_Hours"),
            ("", "Required_Energy_kWh"),
            ("", "Earliest / Latest Window"),
            ("", "Is_Interruptible, Request_Status"),
        ],
        header_color="#1D4ED8",
    )

    hflat = draw_entity(
        ax,
        0.5,
        0.6,
        3.5,
        3.0,
        "HOURLY_FLAT_CONSUMPTION",
        [
            ("PK,FK", "timestamp_start"),
            ("PK,FK", "Flat_ID -> FLATS_MASTER"),
            ("", "Flat_Number"),
            ("", "avg_power_kw (float)"),
            ("", "energy_kwh (float)"),
            ("", "(4,233,600 cleaned rows)"),
        ],
        header_color="#059669",
    )

    hbld = draw_entity(
        ax,
        5.5,
        0.6,
        3.7,
        2.7,
        "HOURLY_BUILDING_CONSUMPTION",
        [
            ("PK", "timestamp_start (datetime)"),
            ("", "total_power_kw (float)"),
            ("", "total_energy_kwh (float)"),
            ("", "flat_count (200)"),
            ("", "(21,168 cleaned hours)"),
        ],
        header_color="#047857",
    )

    app_ops = draw_entity(
        ax,
        6.0,
        3.65,
        3.5,
        1.55,
        "APPLIANCE_CONSUMPTION",
        [
            ("PK", "Operation_ID (str)"),
            ("FK", "Flat_ID, Device_ID"),
            ("", "Operating_Duration_Hours, Energy_kWh"),
        ],
        header_color="#0E7490",
    )

    emails = draw_entity(
        ax,
        11.4,
        2.5,
        4.0,
        2.2,
        "EMAIL_DELIVERY_LOGS",
        [
            ("PK", "log_id (str)"),
            ("FK", "request_id -> FLEXIBLE_REQUESTS"),
            ("FK", "flat_number -> FLATS_MASTER"),
            ("", "recipient_email, subject, status"),
        ],
        header_color="#0F766E",
    )

    meta = draw_entity(
        ax,
        11.4,
        0.5,
        4.0,
        1.7,
        "METER_TELEMETRY_META",
        [
            ("PK", "Timestamp (15-min)"),
            ("", "Building_Active_Power_kW, Voltage_V"),
            ("", "Current_A, Power_Factor, Meter_Status"),
        ],
        header_color="#475569",
    )

    connect(ax, flats["right"], apps["left"], "owns", "1", "N", ly_off=0.22)
    connect(ax, apps["right"], reqs["left"], "schedules", "1", "N", ly_off=0.22)
    connect(ax, flats["bottom"], hflat["top"], "records", "1", "N", lx_off=0.65, ly_off=0.0)
    connect(ax, hbld["left"], hflat["right"], "aggregates", "1", "N", ly_off=0.22)
    connect(ax, apps["bottom"], app_ops["top"], "logs usage", "1", "N", lx_off=0.95, ly_off=0.0)
    connect(ax, reqs["bottom"], emails["top"], "triggers", "1", "N", lx_off=0.85, ly_off=0.0)
    connect(ax, meta["left"], hbld["right"], "rolls up", "1", "N", ly_off=0.22)

    fig.tight_layout()
    fig.savefig(OUT_PNG, dpi=240, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved ER diagram: {OUT_PNG} ({OUT_PNG.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
