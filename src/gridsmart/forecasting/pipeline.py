"""End-to-end Module 07 training and walk-forward validation pipeline."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import joblib
import pandas as pd

from gridsmart.exceptions import DataValidationError
from gridsmart.features.config import load_feature_settings
from gridsmart.features.schema import FeatureSchema
from gridsmart.forecasting.config import ForecastingSettings, load_forecasting_settings
from gridsmart.forecasting.evaluator import (
    extract_complete_daily_origins,
    train_and_evaluate_model,
)
from gridsmart.forecasting.metrics import ForecastMetricsSummary
from gridsmart.forecasting.models import build_candidate_models
from gridsmart.forecasting.visualizations import generate_forecast_visualizations
from gridsmart.logging import get_logger


@dataclass(frozen=True)
class ForecastingPipelineResult:
    """Outputs and summary metrics produced by Module 07 forecasting pipeline."""

    best_model_name: str
    primary_selection_metric: str
    comparison_df: pd.DataFrame
    model_artifacts: dict[str, Path]
    comparison_csv_path: Path
    predictions_csv_path: Path
    daily_errors_csv_path: Path
    hourly_errors_csv_path: Path
    split_summary_json_path: Path
    evaluation_report_md_path: Path
    training_metadata_json_path: Path
    figure_paths: list[Path]


def _require_file(path: Path, label: str) -> None:
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Required {label} not found: {path}")


def _sort_comparison_frame(
    summaries: list[ForecastMetricsSummary],
    primary_metric: str,
) -> pd.DataFrame:
    df = pd.DataFrame([s.model_dump() for s in summaries])
    if primary_metric not in df.columns:
        raise DataValidationError(f"Unknown primary_selection_metric: {primary_metric}")

    df["_metric_missing"] = df[primary_metric].isna()
    df["_metric_sort"] = df[primary_metric].fillna(float("inf"))
    df = (
        df.sort_values(
            by=["_metric_missing", "_metric_sort", "rmse_kw", "mae_kw", "model_name"],
            ascending=[True, True, True, True, True],
            kind="mergesort",
        )
        .drop(columns=["_metric_missing", "_metric_sort"])
        .reset_index(drop=True)
    )
    df.insert(0, "rank", range(1, len(df) + 1))
    return df


def _render_markdown_report(
    *,
    comparison_df: pd.DataFrame,
    split_summary: dict[str, object],
    best_model_name: str,
    primary_metric: str,
    hourly_errors_df: pd.DataFrame,
    figure_paths: list[Path],
) -> str:
    lines: list[str] = [
        "# Module 07 — Forecasting Model Training & Walk-Forward Validation Report",
        "",
        "## 1. Chronological Dataset Splits & Isolation Policy",
        "",
        f"- **Target**: `{split_summary['target_column']}` ({split_summary['target_unit']})",
        f"- **Horizon**: {split_summary['horizon_hours']} hours (complete daily origins)",
        (
            f"- **Training Split**: {split_summary['train_start']} to "
            f"{split_summary['train_end']} ({split_summary['train_rows']:,} rows)"
        ),
        (
            f"- **Validation Split**: {split_summary['validation_start']} to "
            f"{split_summary['validation_end']} ({split_summary['validation_rows']:,} rows, "
            f"{split_summary['validation_windows']} complete 24h windows)"
        ),
        f"- **Held-Out Test Split Untouched**: `{split_summary['held_out_test_untouched']}`",
        "",
        "## 2. Walk-Forward Validation Model Comparison",
        "",
        f"Ranked ascending by `{primary_metric}` (all models evaluated over identical "
        f"{split_summary['validation_windows']} complete 24h recursive origins):",
        "",
        "| Rank | Model | MAE (kW) | RMSE (kW) | WAPE (%) | MAPE (%) | R² | "
        "Mean Abs Peak Err (kW) | Mean Abs Peak Timing Err (h) | Exact Peak Hour Match (%) |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for row in comparison_df.to_dict(orient="records"):
        wape_str = (
            f"{row['wape_pct']:.3f}" if pd.notna(row["wape_pct"]) else str(row["wape_status"])
        )
        mape_str = (
            f"{row['mape_pct']:.3f}" if pd.notna(row["mape_pct"]) else str(row["mape_status"])
        )
        r2_str = f"{row['r2_score']:.4f}" if pd.notna(row["r2_score"]) else str(row["r2_status"])
        lines.append(
            f"| {int(row['rank'])} | `{row['model_name']}` | {row['mae_kw']:.3f} | "
            f"{row['rmse_kw']:.3f} | {wape_str} | {mape_str} | {r2_str} | "
            f"{row['mean_abs_peak_magnitude_error_kw']:.3f} | "
            f"{row['mean_abs_peak_timing_error_hours']:.3f} | "
            f"{row['exact_peak_hour_match_pct']:.2f}% |"
        )

    best_row = comparison_df.iloc[0]
    best_hourly = hourly_errors_df[hourly_errors_df["model_name"] == best_model_name].sort_values(
        "mae_kw", ascending=False
    )
    worst_hour = best_hourly.iloc[0]
    best_hour = best_hourly.iloc[-1]

    lines.extend(
        [
            "",
            "## 3. Best Validation Model Summary",
            "",
            f"- **Selected Model (Validation Only)**: `{best_model_name}`",
            (
                f"- **Validation Accuracy**: MAE = {best_row['mae_kw']:.3f} kW, "
                f"RMSE = {best_row['rmse_kw']:.3f} kW, "
                f"WAPE = {best_row['wape_pct']:.3f}%, "
                f"R² = {best_row['r2_score']:.4f}"
            ),
            (
                f"- **Peak Demand Accuracy**: Mean Abs Peak Error = "
                f"{best_row['mean_abs_peak_magnitude_error_kw']:.3f} kW, "
                f"Mean Abs Timing Error = {best_row['mean_abs_peak_timing_error_hours']:.3f} h, "
                f"Exact Peak Hour Match = {best_row['exact_peak_hour_match_pct']:.2f}%"
            ),
            (
                f"- **Highest / Lowest Error Hour ({best_model_name})**: "
                f"Hour {int(worst_hour['hour_of_day']):02d}:00 "
                f"(MAE {worst_hour['mae_kw']:.3f} kW) vs "
                f"Hour {int(best_hour['hour_of_day']):02d}:00 "
                f"(MAE {best_hour['mae_kw']:.3f} kW)"
            ),
            "",
            "## 4. Generated Evaluation Figures",
            "",
        ]
    )
    for fig_path in figure_paths:
        lines.append(f"- `{fig_path.as_posix()}`")
    lines.append("")
    return "\n".join(lines)


def run_forecasting_pipeline(
    settings: ForecastingSettings | None = None,
) -> ForecastingPipelineResult:
    """Train all 5 forecasting models and run zero-leakage 24h walk-forward validation."""
    cfg = settings or load_forecasting_settings()
    logger = get_logger("forecasting.pipeline")

    _require_file(cfg.input.hourly_parquet, "hourly demand parquet")
    _require_file(cfg.input.train_parquet, "training feature parquet")
    _require_file(cfg.input.validation_parquet, "validation feature parquet")
    _require_file(cfg.input.feature_schema_json, "feature schema JSON")
    _require_file(cfg.input.feature_config_yaml, "feature config YAML")

    feature_settings = load_feature_settings(cfg.input.feature_config_yaml)
    feature_schema = FeatureSchema.model_validate_json(
        cfg.input.feature_schema_json.read_text(encoding="utf-8")
    )

    ts_col = feature_settings.dataset.timestamp_column
    horizon = cfg.evaluation.horizon_hours

    train_df = pd.read_parquet(cfg.input.train_parquet)
    val_df = pd.read_parquet(cfg.input.validation_parquet)
    hourly_df = pd.read_parquet(cfg.input.hourly_parquet)

    train_df[ts_col] = pd.to_datetime(train_df[ts_col])
    val_df[ts_col] = pd.to_datetime(val_df[ts_col])
    hourly_df[ts_col] = pd.to_datetime(hourly_df[ts_col])

    train_df = train_df.sort_values(ts_col, kind="mergesort").reset_index(drop=True)
    val_df = val_df.sort_values(ts_col, kind="mergesort").reset_index(drop=True)
    hourly_df = hourly_df.sort_values(ts_col, kind="mergesort").reset_index(drop=True)

    train_start = pd.Timestamp(train_df[ts_col].min())
    train_end = pd.Timestamp(train_df[ts_col].max())
    val_start = pd.Timestamp(val_df[ts_col].min())
    val_end = pd.Timestamp(val_df[ts_col].max())

    if train_end >= val_start:
        raise DataValidationError(
            "Chronological split overlap detected: "
            f"train_end ({train_end}) >= val_start ({val_start})"
        )

    # Strictly exclude held-out test records from history_df during Module 07 validation.
    history_df = hourly_df[hourly_df[ts_col] <= val_end].copy()

    forecast_origins = extract_complete_daily_origins(
        val_df, timestamp_col=ts_col, horizon_hours=horizon
    )

    logger.info(
        "starting_forecast_evaluation",
        extra={
            "train_rows": int(len(train_df)),
            "validation_rows": int(len(val_df)),
            "validation_origins": int(len(forecast_origins)),
            "horizon_hours": horizon,
            "held_out_test_excluded": True,
        },
    )

    cfg.outputs.models_dir.mkdir(parents=True, exist_ok=True)
    cfg.outputs.report_dir.mkdir(parents=True, exist_ok=True)
    cfg.outputs.figures_dir.mkdir(parents=True, exist_ok=True)

    summaries: list[ForecastMetricsSummary] = []
    pred_frames: list[pd.DataFrame] = []
    daily_frames: list[pd.DataFrame] = []
    hourly_frames: list[pd.DataFrame] = []
    model_artifacts: dict[str, Path] = {}

    for candidate in build_candidate_models(cfg):
        fitted_model, summary, pred_df, daily_df, hourly_df_model = train_and_evaluate_model(
            candidate,
            train_df=train_df,
            history_df=history_df,
            forecast_origins=forecast_origins,
            feature_settings=feature_settings,
            feature_schema=feature_schema,
            horizon_hours=horizon,
        )
        artifact_path = cfg.outputs.models_dir / f"{fitted_model.model_name}.joblib"
        joblib.dump(fitted_model, artifact_path)
        model_artifacts[fitted_model.model_name] = artifact_path

        summaries.append(summary)
        pred_frames.append(pred_df)
        daily_frames.append(daily_df)
        hourly_frames.append(hourly_df_model)

        logger.info(
            "model_evaluated",
            extra={
                "model_name": summary.model_name,
                "mae_kw": round(summary.mae_kw, 4),
                "rmse_kw": round(summary.rmse_kw, 4),
                "wape_pct": round(summary.wape_pct, 4) if summary.wape_pct is not None else None,
                "r2_score": round(summary.r2_score, 4) if summary.r2_score is not None else None,
                "training_time_seconds": summary.training_time_seconds,
                "inference_time_seconds": summary.inference_time_seconds,
            },
        )

    comparison_df = _sort_comparison_frame(summaries, cfg.evaluation.primary_selection_metric)
    best_model_name = str(comparison_df.iloc[0]["model_name"])

    all_preds_df = pd.concat(pred_frames, ignore_index=True)
    all_daily_df = pd.concat(daily_frames, ignore_index=True)
    all_hourly_df = pd.concat(hourly_frames, ignore_index=True)

    comparison_csv_path = cfg.outputs.report_dir / "model_comparison.csv"
    predictions_csv_path = cfg.outputs.report_dir / "validation_predictions.csv"
    daily_errors_csv_path = cfg.outputs.report_dir / "daily_validation_errors.csv"
    hourly_errors_csv_path = cfg.outputs.report_dir / "hourly_validation_errors.csv"

    comparison_df.to_csv(comparison_csv_path, index=False)
    all_preds_df.to_csv(predictions_csv_path, index=False)
    all_daily_df.to_csv(daily_errors_csv_path, index=False)
    all_hourly_df.to_csv(hourly_errors_csv_path, index=False)

    figure_paths = generate_forecast_visualizations(
        comparison_df=comparison_df,
        predictions_df=all_preds_df,
        daily_errors_df=all_daily_df,
        hourly_errors_df=all_hourly_df,
        figures_dir=cfg.outputs.figures_dir,
    )

    split_summary: dict[str, object] = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "dataset_id": feature_schema.dataset_id,
        "feature_version": feature_schema.feature_version,
        "target_column": feature_schema.target_column,
        "target_unit": feature_schema.target_unit,
        "horizon_hours": horizon,
        "train_rows": int(len(train_df)),
        "train_windows": int(len(train_df) // horizon),
        "train_start": train_start.strftime("%Y-%m-%d %H:%M:%S"),
        "train_end": train_end.strftime("%Y-%m-%d %H:%M:%S"),
        "validation_rows": int(len(val_df)),
        "validation_windows": int(len(forecast_origins)),
        "validation_start": val_start.strftime("%Y-%m-%d %H:%M:%S"),
        "validation_end": val_end.strftime("%Y-%m-%d %H:%M:%S"),
        "held_out_test_untouched": True,
        "test_parquet_path": cfg.input.test_parquet.as_posix(),
    }

    split_summary_json_path = cfg.outputs.report_dir / "dataset_split_summary.json"
    split_summary_json_path.write_text(json.dumps(split_summary, indent=2), encoding="utf-8")

    training_metadata = {
        "generated_at_utc": split_summary["generated_at_utc"],
        "random_seed": cfg.evaluation.random_seed,
        "primary_selection_metric": cfg.evaluation.primary_selection_metric,
        "best_model_name": best_model_name,
        "feature_schema_version": feature_schema.schema_version,
        "feature_version": feature_schema.feature_version,
        "feature_names": feature_schema.feature_names,
        "split_summary": split_summary,
        "model_artifacts": {name: path.as_posix() for name, path in model_artifacts.items()},
    }
    training_metadata_json_path = cfg.outputs.models_dir / "training_metadata.json"
    training_metadata_json_path.write_text(
        json.dumps(training_metadata, indent=2), encoding="utf-8"
    )

    evaluation_report_md_path = cfg.outputs.report_dir / "forecasting_evaluation_report.md"
    evaluation_report_md_path.write_text(
        _render_markdown_report(
            comparison_df=comparison_df,
            split_summary=split_summary,
            best_model_name=best_model_name,
            primary_metric=cfg.evaluation.primary_selection_metric,
            hourly_errors_df=all_hourly_df,
            figure_paths=figure_paths,
        ),
        encoding="utf-8",
    )

    logger.info(
        "forecasting_pipeline_completed",
        extra={
            "best_model_name": best_model_name,
            "comparison_csv": comparison_csv_path.as_posix(),
            "figure_count": len(figure_paths),
        },
    )

    return ForecastingPipelineResult(
        best_model_name=best_model_name,
        primary_selection_metric=cfg.evaluation.primary_selection_metric,
        comparison_df=comparison_df,
        model_artifacts=model_artifacts,
        comparison_csv_path=comparison_csv_path,
        predictions_csv_path=predictions_csv_path,
        daily_errors_csv_path=daily_errors_csv_path,
        hourly_errors_csv_path=hourly_errors_csv_path,
        split_summary_json_path=split_summary_json_path,
        evaluation_report_md_path=evaluation_report_md_path,
        training_metadata_json_path=training_metadata_json_path,
        figure_paths=figure_paths,
    )
