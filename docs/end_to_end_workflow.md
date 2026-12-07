# GridSmart End-to-End System Workflow

## 1. Architecture Separation: Offline vs Online

GridSmart cleanly decouples computationally heavy **offline dataset preparation & model selection** from deterministic **online inference, peak risk detection, device scheduling, and interactive serving**:

```text
OFFLINE PIPELINE (`run_offline_pipeline` / `--mode offline`)
  [1. Ingestion] -> [2. Profiling] -> [3. Cleaning] -> [4. Hourly Transform & DB Load]
       -> [5. Feature Engineering (70/15/15 chronological)] -> [6. Tune, Freeze & Evaluate Model]
       Outputs: PostgreSQL `datasets` & `hourly_energy_readings`, `models/module_08/*`, `reports/*`

ONLINE WORKFLOW (`run_online_workflow` / `--mode online` / FastAPI + React UI)
  [Compatibility Check] -> [7. 24h Forecast (`POST /api/v1/forecasts`)] -> [8. Peak Analysis]
       -> [9. Scenario / DB Devices] -> [10. HiGHS MILP] -> [11. Independent Validator]
       -> [12-13. Metrics & Persistent DB Storage] -> [14. React + Recharts Website]
```

- **Zero Future Leakage Guarantee:** Offline chronological split (`70% train / 15% val / 15% test`) freezes winning model hyperparameters using validation WAPE/RMSE before touching held-out test metrics. Online forecasting queries strictly historical observations strictly before `forecast_origin`.
- **Recoverable vs Deterministic Failures:** Transient `DatabaseConnectionError` faults use bounded exponential-backoff retries (`RetryPolicy` via `execute_with_retry`). Deterministic validation errors (`DataValidationError`, `ConfigurationError`, `FileNotFoundError`, `infeasible` MILP constraints) fail fast cleanly and record `overall_status = "failed"`.
- **Restart Safety:** Datasets, hourly demand, forecast runs, 24 forecast points, peak analyses, scenarios, registered flexible devices (`api_devices`), and MILP optimization runs persist transactionally in PostgreSQL (or SQLite for isolated E2E runs). Restarting the FastAPI server or browser restores previously saved runs identically.

---

## 2. Reproducible Commands

### Offline Full Training Pipeline
```bash
uv run python -m scripts.run_e2e_pipeline --mode offline --skip-ingestion --use-env-db
```

### Approved-Model Historical Replay Demonstration
Runs the full forecast -> peak risk -> flexible scenario -> HiGHS MILP optimization -> report workflow on held-out community demand (`2014-08-26T00:00:00` by default):
```bash
uv run python -m scripts.run_e2e_pipeline --mode demo --forecast-origin 2014-08-26T00:00:00 --scenario-level medium
```
(Add `--use-env-db` to run directly against PostgreSQL configured in `.env`.)

### Interactive Web Application (Backend + Frontend)
```bash
# Terminal 1: FastAPI REST Server
uv run python -m scripts.run_api_e2e --host 127.0.0.1 --port 8000

# Terminal 2: React Frontend (Vite Dev or Built Preview)
cd frontend
npm run dev
```
Open `http://127.0.0.1:5173` (or `http://127.0.0.1:4173` when using `npm run preview`).
