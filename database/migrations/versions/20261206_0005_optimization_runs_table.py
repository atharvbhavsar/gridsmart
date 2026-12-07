"""Add Module 12 optimization_runs table linked to scenarios and forecast runs.

Revision ID: 20261206_0005
Revises: 20261206_0004
Create Date: 2026-12-06 20:05:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261206_0005"
down_revision = "20261206_0004"
branch_labels = None
depends_on = None

SCHEMA_NAME = "gridsmart"


def upgrade() -> None:
    op.create_table(
        "optimization_runs",
        sa.Column("optimization_id", sa.String(length=64), nullable=False),
        sa.Column("scenario_id", sa.String(length=64), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("solver_name", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("is_valid_schedule", sa.Boolean(), nullable=False),
        sa.Column("original_peak_kw", sa.Float(), nullable=False),
        sa.Column("optimized_peak_kw", sa.Float(), nullable=True),
        sa.Column("peak_reduction_kw", sa.Float(), nullable=True),
        sa.Column("peak_reduction_pct", sa.Float(), nullable=True),
        sa.Column("solve_time_seconds", sa.Float(), nullable=False),
        sa.Column("flexible_energy_preserved", sa.Boolean(), nullable=False),
        sa.Column("result_payload_json", sa.Text(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('optimal', 'feasible', 'infeasible', 'unbounded', 'timeout', 'error')",
            name="ck_opt_runs_status",
        ),
        sa.CheckConstraint("original_peak_kw >= 0.0", name="ck_opt_runs_orig_peak"),
        sa.CheckConstraint("solve_time_seconds >= 0.0", name="ck_opt_runs_solve_time"),
        sa.ForeignKeyConstraint(
            ["scenario_id"],
            [f"{SCHEMA_NAME}.simulation_scenarios.scenario_id"],
            ondelete="CASCADE",
        ),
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
        sa.PrimaryKeyConstraint("optimization_id"),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_opt_runs_scenario_id",
        "optimization_runs",
        ["scenario_id"],
        schema=SCHEMA_NAME,
    )


def downgrade() -> None:
    op.drop_index("ix_opt_runs_scenario_id", table_name="optimization_runs", schema=SCHEMA_NAME)
    op.drop_table("optimization_runs", schema=SCHEMA_NAME)
