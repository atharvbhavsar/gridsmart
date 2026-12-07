# GridSmart — Data Science Project Structure

This repository follows a standard stage-ordered Data Science & Machine Learning engineering layout for **GreenView Residency (1 Building, 20 Floors, 200 Flats)**.

## Ordered Execution Pipeline (`pipelines/`)

Run stages sequentially or all at once from the project root:

1. [`pipelines/01_generate_raw_dataset.py`](../pipelines/01_generate_raw_dataset.py) — Build raw noisy Excel workbook (`GridSmart_Final_Raw_Dataset.xlsx`)
2. [`pipelines/02_clean_and_process_data.py`](../pipelines/02_clean_and_process_data.py) — Clean raw data into Parquet datasets + `GridSmart_Final_Cleaned_Dataset.xlsx`
3. [`pipelines/03_train_and_evaluate_ml.py`](../pipelines/03_train_and_evaluate_ml.py) — Train & evaluate building and 200-flat forecasting models (`random_forest` / `xgboost`)
4. [`pipelines/04_run_peak_optimization.py`](../pipelines/04_run_peak_optimization.py) — Run MILP peak demand minimization (`Minimize P_max`)
5. [`pipelines/05_run_full_pipeline.py`](../pipelines/05_run_full_pipeline.py) — Execute Stages 01 → 04 end-to-end

## Directory Map (Data Science Lifecycle Order)

```text
GridSmart/
├── configs/                                  # 01. Experiment & building configuration
│   └── final_building.yaml
│
├── data/                                     # 02. Data lifecycle layers
│   └── final_building/
│       ├── raw/
│       │   └── GridSmart_Final_Raw_Dataset.xlsx
│       ├── interim/                          # Intermediate truth & validation baselines
│       ├── processed/                        # Cleaned Parquets + Cleaned Excel workbook
│       │   ├── GridSmart_Final_Cleaned_Dataset.xlsx
│       │   ├── flats_master.parquet
│       │   ├── appliances_master.parquet
│       │   ├── hourly_building_consumption.parquet
│       │   ├── hourly_flat_consumption.parquet
│       │   ├── appliance_consumption.parquet
│       │   └── flexible_requests.parquet
│       └── metadata/                         # Anomaly manifest & email logs
│
├── notebooks/                                # 03. Exploratory Data Analysis (EDA)
│   └── 01_eda_electricity_load.ipynb
│
├── src/gridsmart/final_building/             # 04. Core modular Data Science package
│   ├── config.py                             # Settings & path loader
│   ├── excel_builder.py                      # Stage 01: Raw dataset & defect generator
│   ├── de_pipeline.py                        # Stage 02: Causal data cleaning & aggregation
│   ├── ml_pipeline.py                        # Stage 03: Feature engineering, training & recursive 24h eval
│   ├── milp_optimizer.py                     # Stage 04: PuLP/HiGHS MILP peak-shaving solver
│   ├── email_service.py                      # Stage 05: Per-flat HTML SMTP notifications
│   ├── pdf_reports.py                        # Stage 06: Formal PDF forecast & schedule reports
│   └── service.py                            # Unified service facade
│
├── pipelines/                                # 05. Numbered stage entry-points (01 -> 05)
│   ├── 01_generate_raw_dataset.py
│   ├── 02_clean_and_process_data.py
│   ├── 03_train_and_evaluate_ml.py
│   ├── 04_run_peak_optimization.py
│   └── 05_run_full_pipeline.py
│
├── models/final_building/                    # 06. Trained model artifacts
│   ├── building_model.joblib
│   └── flat_shared_model.joblib
│
├── reports/final_building/                   # 07. Metrics, comparisons & predictions
│   ├── data_quality_report.json
│   ├── evaluation_summary.json
│   ├── model_comparison.csv
│   ├── training_history.json
│   ├── test_predictions.csv
│   └── per_flat_evaluation.parquet
│
├── backend/                                  # 08. FastAPI serving layer
│   └── routers/final_building.py
│
├── frontend/                                 # 09. React + TypeScript dashboard
│   └── src/pages/final/
│
└── tests/                                    # 10. Automated unit & E2E verification
    └── unit/test_final_building.py
```
