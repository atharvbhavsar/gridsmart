"""Add Module 10 peak_analyses table linked to forecast_runs and datasets.

Revision ID: 20261206_0003
Revises: 20261206_0002
Create Date: 2026-12-06 19:50:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261206_0003"
down_revision = "20261206_0002"
branch_labels = None
depends_on = None

SCHEMA_NAME = "gridsmart"


def upgrade() -> None:
    op.create_table(
        "peak_analyses",
        sa.Column("analysis_id", sa.String(length=64), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("model_version", sa.String(length=128), nullable=False),
        sa.Column("forecast_origin", sa.DateTime(timezone=False), nullable=False),
        sa.Column("peak_kw", sa.Float(), nullable=False),
        sa.Column("min_kw", sa.Float(), nullable=False),
        sa.Column("average_kw", sa.Float(), nullable=False),
        sa.Column("total_kwh", sa.Float(), nullable=False),
        sa.Column("load_factor", sa.Float(), nullable=True),
        sa.Column("configured_capacity_kw", sa.Float(), nullable=True),
        sa.Column("is_simulated_capacity", sa.Boolean(), nullable=False),
        sa.Column("overall_risk_level", sa.String(length=32), nullable=False),
        sa.Column("high_risk_hour_count", sa.Integer(), nullable=False),
        sa.Column("exceedance_hour_count", sa.Integer(), nullable=False),
        sa.Column("peak_period_count", sa.Integer(), nullable=False),
        sa.Column("result_payload_json", sa.Text(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("peak_kw >= 0.0", name="ck_peak_analyses_peak_kw"),
        sa.CheckConstraint("min_kw >= 0.0", name="ck_peak_analyses_min_kw"),
        sa.CheckConstraint("average_kw >= 0.0", name="ck_peak_analyses_avg_kw"),
        sa.CheckConstraint("total_kwh >= 0.0", name="ck_peak_analyses_total_kwh"),
        sa.CheckConstraint("high_risk_hour_count >= 0", name="ck_peak_analyses_high_risk_cnt"),
        sa.CheckConstraint("exceedance_hour_count >= 0", name="ck_peak_analyses_exceed_cnt"),
        sa.CheckConstraint("peak_period_count >= 0", name="ck_peak_analyses_period_cnt"),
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
        sa.PrimaryKeyConstraint("analysis_id"),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_peak_analyses_run_id",
        "peak_analyses",
        ["run_id"],
        schema=SCHEMA_NAME,
    )


def downgrade() -> None:
    op.drop_index("ix_peak_analyses_run_id", table_name="peak_analyses", schema=SCHEMA_NAME)
    op.drop_table("peak_analyses", schema=SCHEMA_NAME)
