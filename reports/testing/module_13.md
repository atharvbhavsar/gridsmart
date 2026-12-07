# Independent QA Report — Module 13: Optimization Evaluation

- **Module Name:** Module 13 — Optimization Evaluation
- **Date:** 2026-12-06
- **Config Used:** `configs/evaluation.yaml` (`6` held-out test days × `4` flexibility scenarios × `4` methods = `96` runs; `random_seed=42`)
- **Final Module Status:** **PASS**

---

## 1. Independent QA Checklist Verified

| QA Check | Requirement | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Deterministic greedy baseline under identical constraints | `solve_greedy_schedule` uses `B_pred` only, respects enabled/disabled status, allowed intervals, deadlines, non-interruptible continuity, preserves energy (`100%`), and passes `validate_optimized_schedule` (`test_load_evaluation_settings_and_greedy_baseline`) | PASS |
| QA-02 | Schedules generated strictly on `B_pred` without future actual access | `test_deployable_schedules_isolated_from_actuals_and_negative_realized_case`: mutating `B_actual` leaves `greedy` & `milp` forecast peaks and `shifted_energy_kwh` bit-for-bit identical; `milp_oracle_reference` explicitly marked `is_deployable=false` | PASS |
| QA-03 | Forecast vs realized evaluation & negative realized benefit cases | Separate forecast-expected and realized actual metrics persisted across all `96` rows; tests and real experiment explicitly confirm cases with `realized_peak_reduction_kw < 0` (`-238.69 kW` on `2014-09-24`) and eroded realized benefits (`14/24` MILP runs) | PASS |
| QA-04 | Zero-improvement & limited-flexibility cases | `limited_flexibility` scenario produces exact `0.00 kW` reduction and `0.00 kWh` shifted energy across all methods and days | PASS |
| QA-05 | Energy conservation & zero constraint violations | Verified `energy_preserved=True` on **`96/96`** runs and `constraint_violations=0` on **`96/96`** runs | PASS |
| QA-06 | Reports, CSV/JSON tables, and comparative visualizations | Saved `experiment_results.{csv,json}`, `summary_by_method_and_level.csv`, `summary_by_day.csv`, `optimization_evaluation_report.md`, and `4` PNG figures in `reports/optimization_eval/figures/` | PASS |

---

## 2. Empirical Summary (6 Held-Out Test Days × 4 Scenarios)

| Scenario Level | Method | Deployable | Mean Forecast Red (kW) | Mean Realized Red (kW) | Mean Shifted (kWh) | Realized LF | Mean Solve (s) |
|---|---|---|---:|---:|---:|---:|---:|
| `limited_flexibility` | `greedy` / `milp` / `original` | `True` | `0.00` | `0.00` | `0.00` | `0.7075` | `0.0001` / `0.0024` |
| `low` | `greedy` | `True` | `1,234.41` | `1,375.01` | `13,720.44` | `0.7108` | `0.0002` |
| `low` | `milp` | `True` | `1,234.41` | `583.83` | `2,479.07` | `0.7086` | `0.0156` |
| `low` | `milp_oracle_reference` | `False` | `293.36` | `1,425.63` | `2,235.23` | `0.7110` | `0.0124` |
| `medium` | `greedy` | `True` | `2,344.67` | `2,150.34` | `26,169.99` | `0.7130` | `0.0004` |
| `medium` | `milp` | `True` | `2,344.67` | `1,139.05` | `4,037.79` | `0.7099` | `0.0246` |
| `medium` | `milp_oracle_reference` | `False` | `826.11` | `2,393.76` | `3,931.97` | `0.7139` | `0.0158` |
| `high` | `greedy` | `True` | `3,915.25` | `3,036.20` | `43,359.30` | `0.7158` | `0.0006` |
| `high` | `milp` | `True` | `3,915.25` | `1,805.49` | `7,013.58` | `0.7116` | `0.0483` |
| `high` | `milp_oracle_reference` | `False` | `1,195.63` | `3,430.30` | `5,751.58` | `0.7173` | `0.0208` |

---

## 3. Execution Commands & Final Check Summary

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
uv run python scripts/evaluate_optimization.py
```

- `uv run ruff check .` -> `All checks passed!`
- `uv run ruff format --check .` -> `142 files already formatted`
- `uv run pytest -m unit -v` -> **`183 passed, 2 deselected, 4562 warnings in 35.15s`** (all 3 tests in `tests/unit/test_optimization_evaluation.py` passed; warnings are upstream PuLP `3.3.2` deprecation notices; 2 live-Docker PostgreSQL integration tests deselected under `-m unit`)
- `uv run python scripts/evaluate_optimization.py` -> exited with `0`, generating `96` evaluation rows and `4` comparative charts in `reports/optimization_eval/`.
