"""Add Module 14 api_devices table for REST device CRUD management.

Revision ID: 20261206_0006
Revises: 20261206_0005
Create Date: 2026-12-06 20:15:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261206_0006"
down_revision = "20261206_0005"
branch_labels = None
depends_on = None

SCHEMA_NAME = "gridsmart"


def upgrade() -> None:
    op.create_table(
        "api_devices",
        sa.Column("device_id", sa.String(length=64), nullable=False),
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("device_type", sa.String(length=32), nullable=False),
        sa.Column("rated_power_kw", sa.Float(), nullable=False),
        sa.Column("required_energy_kwh", sa.Float(), nullable=False),
        sa.Column("required_duration_hours", sa.Integer(), nullable=False),
        sa.Column("earliest_step", sa.Integer(), nullable=False),
        sa.Column("deadline_step", sa.Integer(), nullable=False),
        sa.Column("allowed_intervals_json", sa.Text(), nullable=False),
        sa.Column("interruptible", sa.Boolean(), nullable=False),
        sa.Column("is_overnight_window", sa.Boolean(), nullable=False),
        sa.Column("original_schedule_json", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "device_type IN ('ev_charger', 'washing_machine', 'water_heater', 'water_pump')",
            name="ck_api_devices_type",
        ),
        sa.CheckConstraint("rated_power_kw > 0.0", name="ck_api_devices_power"),
        sa.CheckConstraint("required_energy_kwh > 0.0", name="ck_api_devices_energy"),
        sa.CheckConstraint(
            "required_duration_hours >= 1 AND required_duration_hours <= 24",
            name="ck_api_devices_duration",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            [f"{SCHEMA_NAME}.datasets.dataset_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("device_id"),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_api_devices_dataset_enabled",
        "api_devices",
        ["dataset_id", "enabled"],
        schema=SCHEMA_NAME,
    )


def downgrade() -> None:
    op.drop_index("ix_api_devices_dataset_enabled", table_name="api_devices", schema=SCHEMA_NAME)
    op.drop_table("api_devices", schema=SCHEMA_NAME)
