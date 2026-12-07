"""Add Module 11 simulation_scenarios and simulated_devices tables.

Revision ID: 20261206_0004
Revises: 20261206_0003
Create Date: 2026-12-06 19:58:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261206_0004"
down_revision = "20261206_0003"
branch_labels = None
depends_on = None

SCHEMA_NAME = "gridsmart"


def upgrade() -> None:
    op.create_table(
        "simulation_scenarios",
        sa.Column("scenario_id", sa.String(length=64), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("scenario_level", sa.String(length=16), nullable=False),
        sa.Column("random_seed", sa.Integer(), nullable=False),
        sa.Column("device_count", sa.Integer(), nullable=False),
        sa.Column("enabled_device_count", sa.Integer(), nullable=False),
        sa.Column("background_total_kwh", sa.Float(), nullable=False),
        sa.Column("flexible_total_kwh", sa.Float(), nullable=False),
        sa.Column("original_total_kwh", sa.Float(), nullable=False),
        sa.Column("original_peak_kw", sa.Float(), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("scenario_payload_json", sa.Text(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "scenario_level IN ('low', 'medium', 'high')", name="ck_sim_scenarios_level"
        ),
        sa.CheckConstraint("device_count >= 1", name="ck_sim_scenarios_device_count"),
        sa.CheckConstraint("enabled_device_count >= 0", name="ck_sim_scenarios_enabled_count"),
        sa.CheckConstraint("background_total_kwh >= 0.0", name="ck_sim_scenarios_bg_kwh"),
        sa.CheckConstraint("flexible_total_kwh >= 0.0", name="ck_sim_scenarios_flex_kwh"),
        sa.CheckConstraint("original_total_kwh >= 0.0", name="ck_sim_scenarios_orig_kwh"),
        sa.CheckConstraint("original_peak_kw >= 0.0", name="ck_sim_scenarios_orig_peak"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            [f"{SCHEMA_NAME}.forecast_runs.run_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            [f"{SCHEMA_NAME}.datasets.dataset_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("scenario_id"),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_sim_scenarios_run_level",
        "simulation_scenarios",
        ["run_id", "scenario_level"],
        schema=SCHEMA_NAME,
    )

    op.create_table(
        "simulated_devices",
        sa.Column("scenario_id", sa.String(length=64), nullable=False),
        sa.Column("device_id", sa.String(length=64), nullable=False),
        sa.Column("device_type", sa.String(length=32), nullable=False),
        sa.Column("rated_power_kw", sa.Float(), nullable=False),
        sa.Column("required_energy_kwh", sa.Float(), nullable=False),
        sa.Column("required_duration_hours", sa.Integer(), nullable=False),
        sa.Column("earliest_step", sa.Integer(), nullable=False),
        sa.Column("deadline_step", sa.Integer(), nullable=False),
        sa.Column("interruptible", sa.Boolean(), nullable=False),
        sa.Column("is_overnight_window", sa.Boolean(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("allowed_intervals_json", sa.Text(), nullable=False),
        sa.Column("original_schedule_json", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "device_type IN ('ev_charger', 'washing_machine', 'water_heater', 'water_pump')",
            name="ck_sim_devices_type",
        ),
        sa.CheckConstraint("rated_power_kw > 0.0", name="ck_sim_devices_power"),
        sa.CheckConstraint("required_energy_kwh > 0.0", name="ck_sim_devices_energy"),
        sa.CheckConstraint(
            "required_duration_hours >= 1 AND required_duration_hours <= 24",
            name="ck_sim_devices_duration",
        ),
        sa.ForeignKeyConstraint(
            ["scenario_id"],
            [f"{SCHEMA_NAME}.simulation_scenarios.scenario_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("scenario_id", "device_id"),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_sim_devices_type",
        "simulated_devices",
        ["scenario_id", "device_type"],
        schema=SCHEMA_NAME,
    )


def downgrade() -> None:
    op.drop_index("ix_sim_devices_type", table_name="simulated_devices", schema=SCHEMA_NAME)
    op.drop_table("simulated_devices", schema=SCHEMA_NAME)
    op.drop_index(
        "ix_sim_scenarios_run_level", table_name="simulation_scenarios", schema=SCHEMA_NAME
    )
    op.drop_table("simulation_scenarios", schema=SCHEMA_NAME)
