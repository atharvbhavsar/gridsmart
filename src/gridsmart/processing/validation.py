"""Data quality validation assertions for Module 04 cleaned datasets."""

from __future__ import annotations

import numpy as np
import pandas as pd

from gridsmart.exceptions import DataValidationError
from gridsmart.processing.cleaner import CleaningArtifacts


def validate_cleaned_artifacts(
    artifacts: CleaningArtifacts,
    *,
    expected_sampling_minutes: int = 15,
    allow_missing_timestamps: bool = False,
) -> None:
    """Validate strict invariants on cleaned data, flags, and record reconciliation.

    Raises DataValidationError if any mandatory data quality check fails.
    """
    df = artifacts.cleaned_df
    customer_cols = artifacts.customer_columns
    rec = artifacts.reconciliation

    if df.empty:
        raise DataValidationError("Cleaned dataset is empty")

    if not isinstance(df.index, pd.DatetimeIndex):
        raise DataValidationError(f"Expected DatetimeIndex, got {type(df.index).__name__}")

    if df.index.isna().any():
        raise DataValidationError("Cleaned dataset index contains NaT timestamps")

    if not df.index.is_monotonic_increasing:
        raise DataValidationError("Cleaned dataset timestamps are not monotonically increasing")

    if df.index.duplicated().any():
        raise DataValidationError("Cleaned dataset contains duplicate timestamps")

    if not allow_missing_timestamps and len(df.index) > 1:
        expected = pd.date_range(
            df.index.min(),
            df.index.max(),
            freq=pd.Timedelta(minutes=expected_sampling_minutes),
        )
        missing = expected.difference(df.index)
        if len(missing) > 0:
            raise DataValidationError(
                f"Cleaned dataset has {len(missing)} unresolved missing timestamps"
            )

    missing_cols = [c for c in customer_cols if c not in df.columns]
    if missing_cols:
        raise DataValidationError(f"Missing expected customer columns: {missing_cols[:5]}")

    values_arr = df[customer_cols].to_numpy(dtype=np.float64, copy=False)
    if np.isnan(values_arr).any():
        raise DataValidationError("Cleaned dataset contains unresolved NaN measurements")

    if np.isinf(values_arr).any():
        raise DataValidationError("Cleaned dataset contains unresolved infinite measurements")

    if (values_arr < 0.0).any():
        raise DataValidationError("Cleaned dataset contains unresolved negative measurements")

    # Verify reconciliation equations
    if rec.raw_customers_total != rec.selected_customers_count + rec.excluded_customers_count:
        raise DataValidationError("Customer reconciliation mismatch")

    if rec.final_accepted_rows != rec.accepted_existing_rows + rec.reindexed_missing_rows_added:
        raise DataValidationError(
            "Accepted row count does not equal accepted existing rows + reindexed missing rows"
        )
