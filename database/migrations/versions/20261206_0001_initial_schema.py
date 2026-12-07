"""Initial GridSmart PostgreSQL schema for metadata, customers, hourly load, and quality.

Revision ID: 20261206_0001
Revises:
Create Date: 2026-12-06 18:55:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261206_0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA_NAME = "gridsmart"


def upgrade() -> None:
    op.execute(sa.text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA_NAME}"))

    op.create_table(
        "datasets",
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("dataset_name", sa.String(length=128), nullable=False),
        sa.Column("source_name", sa.String(length=255), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("timestamp_convention", sa.String(length=128), nullable=False),
        sa.Column("power_unit", sa.String(length=16), nullable=False),
        sa.Column("energy_unit", sa.String(length=16), nullable=False),
        sa.Column("resolution_minutes", sa.Integer(), nullable=False),
        sa.Column("customer_count", sa.Integer(), nullable=False),
        sa.Column("customer_population_hash", sa.String(length=64), nullable=False),
        sa.Column("start_timestamp", sa.DateTime(timezone=False), nullable=False),
        sa.Column("end_timestamp", sa.DateTime(timezone=False), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("is_simulated_community", sa.Boolean(), nullable=False),
        sa.Column("processed_file_sha256", sa.String(length=64), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("power_unit = 'kW'", name="ck_datasets_power_unit"),
        sa.CheckConstraint("energy_unit = 'kWh'", name="ck_datasets_energy_unit"),
        sa.CheckConstraint("resolution_minutes > 0", name="ck_datasets_resolution"),
        sa.CheckConstraint("customer_count > 0", name="ck_datasets_customer_count"),
        sa.CheckConstraint("row_count >= 0", name="ck_datasets_row_count"),
        sa.PrimaryKeyConstraint("dataset_id"),
        schema=SCHEMA_NAME,
    )

    op.create_table(
        "customers",
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column("selected_for_community", sa.Boolean(), nullable=False),
        sa.Column("first_nonzero_timestamp", sa.DateTime(timezone=False), nullable=True),
        sa.Column("last_nonzero_timestamp", sa.DateTime(timezone=False), nullable=True),
        sa.Column("completeness_pct", sa.Float(), nullable=False),
        sa.Column("active_zero_pct", sa.Float(), nullable=False),
        sa.Column("mean_kw", sa.Float(), nullable=False),
        sa.Column("max_kw", sa.Float(), nullable=False),
        sa.CheckConstraint(
            "completeness_pct >= 0.0 AND completeness_pct <= 100.0",
            name="ck_customers_completeness",
        ),
        sa.CheckConstraint(
            "active_zero_pct >= 0.0 AND active_zero_pct <= 100.0",
            name="ck_customers_active_zero",
        ),
        sa.CheckConstraint("mean_kw >= 0.0", name="ck_customers_mean_kw"),
        sa.CheckConstraint("max_kw >= 0.0", name="ck_customers_max_kw"),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            [f"{SCHEMA_NAME}.datasets.dataset_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("dataset_id", "customer_id"),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_customers_dataset_selected",
        "customers",
        ["dataset_id", "selected_for_community"],
        unique=False,
        schema=SCHEMA_NAME,
    )

    op.create_table(
        "hourly_energy_readings",
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("timestamp_start", sa.DateTime(timezone=False), nullable=False),
        sa.Column("avg_power_kw", sa.Float(), nullable=False),
        sa.Column("energy_kwh", sa.Float(), nullable=False),
        sa.Column("peak_15min_kw", sa.Float(), nullable=False),
        sa.Column("min_15min_kw", sa.Float(), nullable=False),
        sa.Column("customer_count", sa.Integer(), nullable=False),
        sa.Column("observed_intervals", sa.Integer(), nullable=False),
        sa.Column("expected_intervals", sa.Integer(), nullable=False),
        sa.Column("completeness_ratio", sa.Float(), nullable=False),
        sa.Column("is_complete_hour", sa.Boolean(), nullable=False),
        sa.Column("imputed_interval_count", sa.Integer(), nullable=False),
        sa.Column("imputed_cell_count", sa.Integer(), nullable=False),
        sa.Column("dst_adjusted_intervals", sa.Integer(), nullable=False),
        sa.Column("suspicious_spike_count", sa.Integer(), nullable=False),
        sa.Column("is_simulated_aggregate", sa.Boolean(), nullable=False),
        sa.CheckConstraint("avg_power_kw >= 0.0", name="ck_hourly_avg_power"),
        sa.CheckConstraint("energy_kwh >= 0.0", name="ck_hourly_energy"),
        sa.CheckConstraint("peak_15min_kw >= 0.0", name="ck_hourly_peak_15min"),
        sa.CheckConstraint("min_15min_kw >= 0.0", name="ck_hourly_min_15min"),
        sa.CheckConstraint("customer_count > 0", name="ck_hourly_customer_count"),
        sa.CheckConstraint(
            "observed_intervals >= 1 AND observed_intervals <= 4",
            name="ck_hourly_observed_intervals",
        ),
        sa.CheckConstraint("expected_intervals >= 1", name="ck_hourly_expected_intervals"),
        sa.CheckConstraint(
            "completeness_ratio > 0.0 AND completeness_ratio <= 1.0",
            name="ck_hourly_completeness_ratio",
        ),
        sa.CheckConstraint("imputed_interval_count >= 0", name="ck_hourly_imputed_intervals"),
        sa.CheckConstraint("imputed_cell_count >= 0", name="ck_hourly_imputed_cells"),
        sa.CheckConstraint("dst_adjusted_intervals >= 0", name="ck_hourly_dst_adjusted"),
        sa.CheckConstraint("suspicious_spike_count >= 0", name="ck_hourly_spike_count"),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            [f"{SCHEMA_NAME}.datasets.dataset_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("dataset_id", "timestamp_start"),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_hourly_timestamp_start",
        "hourly_energy_readings",
        ["timestamp_start"],
        unique=False,
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_hourly_dataset_complete",
        "hourly_energy_readings",
        ["dataset_id", "is_complete_hour"],
        unique=False,
        schema=SCHEMA_NAME,
    )

    op.create_table(
        "data_quality_records",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("stage", sa.String(length=64), nullable=False),
        sa.Column("metric_name", sa.String(length=128), nullable=False),
        sa.Column("metric_value", sa.Float(), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("recorded_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            [f"{SCHEMA_NAME}.datasets.dataset_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "dataset_id",
            "stage",
            "metric_name",
            name="uq_quality_dataset_stage_metric",
        ),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_quality_dataset_stage",
        "data_quality_records",
        ["dataset_id", "stage"],
        unique=False,
        schema=SCHEMA_NAME,
    )


def downgrade() -> None:
    op.drop_index("ix_quality_dataset_stage", table_name="data_quality_records", schema=SCHEMA_NAME)
    op.drop_table("data_quality_records", schema=SCHEMA_NAME)
    op.drop_index(
        "ix_hourly_dataset_complete", table_name="hourly_energy_readings", schema=SCHEMA_NAME
    )
    op.drop_index(
        "ix_hourly_timestamp_start", table_name="hourly_energy_readings", schema=SCHEMA_NAME
    )
    op.drop_table("hourly_energy_readings", schema=SCHEMA_NAME)
    op.drop_index("ix_customers_dataset_selected", table_name="customers", schema=SCHEMA_NAME)
    op.drop_table("customers", schema=SCHEMA_NAME)
    op.drop_table("datasets", schema=SCHEMA_NAME)
