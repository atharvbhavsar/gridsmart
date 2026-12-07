# GridSmart — Energy Demand Forecasting & Peak Optimisation

GridSmart is a modular energy demand forecasting and flexible appliance scheduling simulator designed to predict 24-hour electricity demand and optimize flexible electrical loads to reduce peak demand while respecting device and user constraints.

> **Scope note:** Initial versions simulate flexible appliances alongside real historical background electricity demand (`UCI ElectricityLoadDiagrams20112014`). Simulated peak reductions do not represent measured physical grid savings.

## Repository Structure

```text
.
├── configs/                  # Centralized YAML configuration files
├── data/
│   ├── raw/                  # Immutable raw datasets (untracked in Git)
│   ├── interim/              # Intermediate cleaned/validated artifacts (untracked)
│   ├── processed/            # Model-ready datasets (untracked)
│   └── simulation/           # Appliance simulation inputs/outputs (untracked)
├── database/                 # Database schema & migration assets
├── backend/                  # FastAPI backend application (upcoming module)
├── frontend/                 # React + TypeScript dashboard (upcoming module)
├── models/                   # Serialized trained model artifacts (untracked)
├── notebooks/                # Exploratory notebooks
├── reports/
│   └── testing/              # Module verification and QA reports
├── scripts/                  # Operational & verification CLI utilities
├── src/gridsmart/
│   ├── config.py             # Centralized YAML + environment settings loader
│   ├── db.py                 # SQLAlchemy engine & PostgreSQL connectivity checks
│   ├── exceptions.py         # Application-specific exceptions
│   ├── logging.py            # Structured JSON and console logging
│   ├── ingestion/            # Raw data ingestion (upcoming module)
│   ├── profiling/            # Data quality profiling (upcoming module)
│   ├── processing/           # Time-series cleaning & aggregation (upcoming module)
│   ├── features/             # Feature engineering (upcoming module)
│   ├── forecasting/          # 24-hour demand forecasting (upcoming module)
│   └── optimization/         # MILP & baseline appliance scheduling (upcoming module)
└── tests/
    ├── unit/                 # Fast isolated unit tests
    ├── integration/          # Tests requiring external services (PostgreSQL)
    └── e2e/                  # End-to-end tests
```

## Prerequisites

- **Python:** 3.11 (`>=3.11,<3.12`)
- **uv** (recommended) or `pip` + `venv`
- **Docker** and **Docker Compose** (for local PostgreSQL)
- **Git**

## Environment Setup

1. **Create the virtual environment and install locked dependencies:**

   Using `uv` (recommended):

   ```bash
   uv sync --frozen --extra dev
   ```

   Or using standard `venv` + `pip` with the pinned lock file:

   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # Linux/macOS:
   # source .venv/bin/activate
   pip install -r requirements-lock.txt
   pip install --no-deps -e .
   ```

2. **Create your local environment file:**

   ```bash
   # Windows PowerShell:
   Copy-Item .env.example .env
   # Linux/macOS:
   # cp .env.example .env
   ```

   Edit `.env` to set `POSTGRES_PASSWORD` and any environment-specific overrides. Never commit `.env` to Git.

   > **Port conflict note:** If port `5432` is already occupied on your machine (for example, by a local PostgreSQL installation), set `POSTGRES_PORT=5433` in `.env` so Docker Compose binds PostgreSQL to `5433` without colliding.

## Starting PostgreSQL (Docker Compose)

1. Ensure Docker Desktop / Docker Engine is running.
2. Start PostgreSQL in the background:

   ```bash
   docker compose up -d postgres
   ```

3. Check container health:

   ```bash
   docker compose ps
   ```

4. Verify configuration, structured logging, and PostgreSQL connectivity:

   ```bash
   uv run python scripts/check_env.py
   ```

   To verify configuration and logging without a running database:

   ```bash
   uv run python scripts/check_env.py --skip-db
   ```

## Execution & Quality Commands

- **Run all unit tests:**

  ```bash
  uv run pytest -m unit
  ```

- **Run integration tests (requires running PostgreSQL configured via `.env` or environment variables):**

  ```bash
  uv run pytest -m integration
  ```

- **Run all tests:**

  ```bash
  uv run pytest
  ```

- **Run Ruff linter and formatter checks:**

  ```bash
  uv run ruff check .
  uv run ruff format --check .
  ```

## Module 02 — Raw Data Acquisition and Ingestion

1. **Download and extract the raw UCI `ElectricityLoadDiagrams20112014` archive:**

   ```bash
   uv run python scripts/download_dataset.py
   ```

2. **Run idempotent raw ingestion (checksum verification, streaming parse reconciliation, and manifest update):**

   ```bash
   uv run python scripts/ingest_dataset.py
   ```

   Raw files (`electricityloaddiagrams20112014.zip`, `LD2011_2014.txt`, `manifest.json`, `SHA256SUMS.txt`) are written to `data/raw/` (gitignored) and structured ingestion logs are written to `logs/ingestion.jsonl`.

## Module 03 — Data Profiling and Exploratory Data Analysis

1. **Run automated profiling, customer selection, and visualization generation:**

   ```bash
   uv run python scripts/profile_dataset.py
   ```

   Outputs are generated in `reports/profiling/` (`data_quality_report.json`, `customer_profile.csv`, `customer_selection_report.md`, `recommended_cleaning_rules.md`), `reports/figures/*.png`, and `logs/profiling.jsonl`.

2. **Interactive EDA notebook:** `notebooks/01_eda_electricity_load.ipynb`

## Module 04 — Data Cleaning and Quality Validation

1. **Run causal data cleaning, DST handling, spike flagging, and quality validation:**

   ```bash
   uv run python scripts/clean_dataset.py
   ```

   Outputs are generated in `data/interim/` (`cleaned_community_load_15min.parquet`, `rejected_records.parquet`, `cleaning_operations_log.parquet` — gitignored), `reports/cleaning/` (`cleaning_quality_report.json`, `cleaning_quality_summary.md`), and `logs/cleaning.jsonl`.

## Module 05 — Data Transformation and PostgreSQL

1. **Aggregate cleaned 15-minute data into hourly community kW / kWh and export Parquet + CSV:**

   ```bash
   uv run python scripts/transform_dataset.py
   ```

   Outputs are generated in `data/processed/` (`community_load_hourly.{parquet,csv}`, `community_customers.{parquet,csv}` — gitignored) and `reports/transformation/` (`transformation_report.json`, `transformation_summary.md`).

2. **Apply Alembic schema migrations and load hourly data idempotently into PostgreSQL:**

   ```bash
   uv run alembic upgrade head
   uv run python scripts/load_to_postgres.py
   ```

## Module 06 — Feature Engineering

1. **Generate causal features, schema dictionary, and chronological 70/15/15 splits:**

   ```bash
   uv run python scripts/build_features.py
   ```

   Outputs are generated in `data/processed/` (`features_train.parquet`, `features_validation.parquet`, `features_test.parquet` — gitignored) and `reports/features/` (`feature_schema.json`, `feature_engineering_report.json`, `feature_engineering_report.md`).

## Module 07 — Forecasting Models & Walk-Forward Validation

1. **Train baseline and ML models and evaluate via zero-leakage 24-hour walk-forward validation:**

   ```bash
   uv run python scripts/train_forecast_models.py
   ```

   Outputs are generated in `models/module_07/` (`*.joblib`, `training_metadata.json` — gitignored) and `reports/forecasting/` (`model_comparison.csv`, `validation_predictions.csv`, `daily_validation_errors.csv`, `hourly_validation_errors.csv`, `dataset_split_summary.json`, `forecasting_evaluation_report.md`, and `figures/*.png`).

## Module 08 — Hyperparameter Tuning & Held-Out Test Evaluation

1. **Tune candidates on train/validation, freeze winning configuration, and evaluate once on held-out test:**

   ```bash
   uv run python scripts/tune_and_evaluate.py
   ```

   Outputs are generated in `models/module_08/` (`final_model.joblib` — gitignored; `frozen_selection.json`, `model_card.json`, `model_card.md`) and `reports/tuning/` (`validation_tuning_leaderboard.csv`, `test_model_comparison.csv`, `test_predictions.csv`, `test_horizon_errors.csv`, `test_hourly_errors.csv`, `test_daytype_errors.csv`, `test_seasonal_errors.csv`, `model_comparison_report.md`, and `figures/*.png`).

## Module 09 — 24-Hour Forecasting Engine

1. **Generate a 24-hour demand forecast using the approved Module 08 model (historical replay):**

   ```bash
   uv run python scripts/run_forecast.py --origin "2014-07-22 00:00:00" --output-json reports/forecast_engine/example_forecast_2014_07_22.json
   ```

   Add `--save-db` to persist `forecast_runs` and `forecast_points` into PostgreSQL after running `uv run alembic upgrade head`. Note: historical replay uses archived dataset timestamps and is not live metering.

## Module 10 — Peak Demand Detection & Demand-Risk Analysis

1. **Run configurable peak detection and simulated capacity utilization analysis on a 24h forecast:**

   ```bash
   uv run python scripts/detect_peaks.py --forecast-json reports/forecast_engine/example_forecast_2014_07_22.json
   ```

   Outputs are persisted to `reports/peak_detection/` (and optionally PostgreSQL `gridsmart.peak_analyses` with `--save-db`). Capacity thresholds in `configs/peak_risk.yaml` are configurable demonstration parameters and are explicitly labeled as simulated when real feeder capacity is unknown.

## Module 11 — Flexible Load Modelling

1. **Generate reproducible `low`, `medium`, and `high` simulated flexible-load scenarios stacked on background demand:**

   ```bash
   uv run python scripts/generate_device_scenarios.py --forecast-json reports/forecast_engine/example_forecast_2014_07_22.json
   ```

   Outputs are persisted in `reports/scenarios/` (`scenario_{low,medium,high}_*.json`, `device_profiles_*.csv`, `scenario_summary_*.md`, plus optional PostgreSQL persistence via `--save-db`). Simulated devices assume constant rated power per active hour and do not represent measured physical appliances.

## Module 12 — MILP Peak Load Optimization (PuLP + HiGHS)

1. **Minimize 24-hour maximum community electricity demand across flexible devices:**

   ```bash
   uv run python scripts/run_optimization.py --scenario-json reports/scenarios/scenario_medium_2014_07_22.json
   ```

   Outputs (`milp_*.json`, `milp_*.md`) are written to `reports/optimization/` (and optionally persisted to PostgreSQL `gridsmart.optimization_runs` via `--save-db`). Includes lexicographic secondary minimization of device start-time deviation and independent post-solve schedule validation.

## Module 13 — Optimization Evaluation (Forecast-Aware vs Realized)

1. **Evaluate Original, Greedy, and MILP scheduling across held-out test days and flexibility scenarios:**

   ```bash
   uv run python scripts/evaluate_optimization.py
   ```

   Schedules for `greedy` and `milp` are generated strictly using Module 09 predicted background demand `B_pred[t]` and then scored separately on actual held-out background demand `B_actual[t]` (`reports/optimization_eval/`). Any oracle run using actual future demand is explicitly flagged `is_deployable = false`.

## Module 14 — FastAPI Backend Server

1. **Apply all Alembic schema migrations (including `api_devices`) and start the FastAPI server:**

   ```bash
   uv run alembic upgrade head
   uv run python scripts/run_api.py --host 127.0.0.1 --port 8000
   ```

   OpenAPI interactive docs are served at `http://127.0.0.1:8000/docs`. Configure `GRIDSMART_REQUIRE_API_KEY=true`, `GRIDSMART_API_KEY`, and `GRIDSMART_CORS_ORIGINS` before deploying beyond an isolated local demonstration.

## Module 15 — GridSmart Frontend Web Application

1. **Install frontend dependencies, run Vitest tests, and launch the Vite development server:**

   ```bash
   cd frontend
   npm install
   npm run typecheck
   npm test
   npm run build
   npm run dev
   ```

   With the FastAPI backend running on `http://127.0.0.1:8000`, the Vite dev server (`http://127.0.0.1:5173`) proxies `/api`, `/health`, and `/ready` automatically and exposes all six interactive pages (`Overview`, `Forecasting`, `Peak Analysis`, `Device Management`, `Optimization`, and `Results & Reports`).

## Module 16 — End-to-End System Integration

1. **Run the integrated historical-replay workflow with the approved trained model:**

   ```bash
   uv run python -m scripts.run_e2e_pipeline --mode demo --forecast-origin 2014-08-26T00:00:00 --scenario-level medium
   ```

   Executes compatibility verification, 24h forecasting, peak detection, flexible-device simulation, HiGHS MILP optimization, independent schedule validation, and persists JSON/Markdown execution reports under `reports/integration/`. Add `--use-env-db` to execute directly against PostgreSQL (`docker compose up -d postgres`).

2. **Documentation:**
   - [Data Contracts & Compatibility Matrix](docs/data_contracts.md)
   - [End-to-End Workflow & Recovery Architecture](docs/end_to_end_workflow.md)


