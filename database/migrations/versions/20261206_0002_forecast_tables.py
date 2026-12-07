"""Add Module 09 forecast_runs and forecast_points tables to gridsmart schema.

Revision ID: 20261206_0002
Revises: 20261206_0001
Create Date: 2026-12-06 19:40:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261206_0002"
down_revision = "20261206_0001"
branch_labels = None
depends_on = None

SCHEMA_NAME = "gridsmart"


def upgrade() -> None:
    op.create_table(
        "forecast_runs",
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("model_version", sa.String(length=128), nullable=False),
        sa.Column("model_family", sa.String(length=64), nullable=False),
        sa.Column("forecast_strategy", sa.String(length=64), nullable=False),
        sa.Column("feature_version", sa.String(length=32), nullable=False),
        sa.Column("execution_mode", sa.String(length=32), nullable=False),
        sa.Column("forecast_origin", sa.DateTime(timezone=False), nullable=False),
        sa.Column("horizon_hours", sa.Integer(), nullable=False),
        sa.Column("history_start", sa.DateTime(timezone=False), nullable=False),
        sa.Column("history_end", sa.DateTime(timezone=False), nullable=False),
        sa.Column("history_rows_used", sa.Integer(), nullable=False),
        sa.Column("total_predicted_kwh", sa.Float(), nullable=False),
        sa.Column("peak_predicted_kw", sa.Float(), nullable=False),
        sa.Column("uncertainty_method", sa.String(length=64), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("horizon_hours = 24", name="ck_forecast_runs_horizon_24"),
        sa.CheckConstraint("history_rows_used >= 168", name="ck_forecast_runs_history_rows"),
        sa.CheckConstraint("total_predicted_kwh >= 0.0", name="ck_forecast_runs_total_kwh"),
        sa.CheckConstraint("peak_predicted_kw >= 0.0", name="ck_forecast_runs_peak_kw"),
        sa.CheckConstraint(
            "execution_mode IN ('historical_replay', 'scheduled_forecast')",
            name="ck_forecast_runs_exec_mode",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            [f"{SCHEMA_NAME}.datasets.dataset_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("run_id"),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_forecast_runs_dataset_origin",
        "forecast_runs",
        ["dataset_id", "forecast_origin"],
        schema=SCHEMA_NAME,
    )

    op.create_table(
        "forecast_points",
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("horizon_step", sa.Integer(), nullable=False),
        sa.Column("target_timestamp", sa.DateTime(timezone=False), nullable=False),
        sa.Column("predicted_kw", sa.Float(), nullable=False),
        sa.Column("predicted_kwh", sa.Float(), nullable=False),
        sa.Column("lower_bound_kw", sa.Float(), nullable=True),
        sa.Column("upper_bound_kw", sa.Float(), nullable=True),
        sa.CheckConstraint(
            "horizon_step >= 1 AND horizon_step <= 24",
            name="ck_forecast_points_horizon_step",
        ),
        sa.CheckConstraint("predicted_kw >= 0.0", name="ck_forecast_points_predicted_kw"),
        sa.CheckConstraint("predicted_kwh >= 0.0", name="ck_forecast_points_predicted_kwh"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            [f"{SCHEMA_NAME}.forecast_runs.run_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("run_id", "horizon_step"),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_forecast_points_target_ts",
        "forecast_points",
        ["target_timestamp"],
        schema=SCHEMA_NAME,
    )


def downgrade() -> None:
    op.drop_index("ix_forecast_points_target_ts", table_name="forecast_points", schema=SCHEMA_NAME)
    op.drop_table("forecast_points", schema=SCHEMA_NAME)
    op.drop_index("ix_forecast_runs_dataset_origin", table_name="forecast_runs", schema=SCHEMA_NAME)
    op.drop_table("forecast_runs", schema=SCHEMA_NAME)
