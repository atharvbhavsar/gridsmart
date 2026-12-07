# Independent QA Report — Module 12: MILP Peak Load Optimization

- **Module Name:** Module 12 — MILP Peak Load Optimization
- **Date:** 2026-12-06
- **Solver Stack:** PuLP `3.3.2` + HiGHS (`highspy==1.16.1`, `threads=1`, `time_limit_seconds=30.0`, `mip_rel_gap=0.0`, `random_seed=42`)
- **Final Module Status:** **PASS**

---

## 1. Independent QA Checklist Verified

| QA Check | Requirement | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Solver availability & configurable limits | `verify_solver_available` confirms `HiGHS` availability; configures `timeLimit`, `gapRel`, `threads`, and `random_seed` cleanly | PASS |
| QA-02 | Exact MILP formulation (`Minimize Pmax`, `D[t] = B[t] + sum(P[i]*x[i,t])`) | Enforces peak cap `D[t] <= Pmax`, energy/duration preservation, allowed-window/deadline confinement, disabled device zeroing, optional hard grid capacity limits, and contiguous binary start-time variables `s_var[i, s]` for non-interruptible loads (`test_milp_optimal_peak_reduction_and_determinism`) | PASS |
| QA-03 | Horizon boundary & constant-power compatibility policies | Rejects incompatible energy/duration requirements rather than silently rounding; enforces `beyond_horizon_policy` (`reject` vs `clip_to_horizon_if_feasible`) (`test_milp_infeasible_hard_cap_and_beyond_horizon_policy`) | PASS |
| QA-04 | Explicit solver status distinction & infeasibility handling | Distinguishes `optimal`, `feasible` (e.g. time-limit with valid incumbent), `infeasible` (`hard_capacity < background_peak` or empty contiguous window), `unbounded`, `timeout`, and `error`; never returns invalid schedules as successful | PASS |
| QA-05 | Independent post-solve schedule validator | `validate_optimized_schedule` independently checks binary schedules, disabled units, allowed windows, deadlines, continuity, energy preservation, `D[t]` reconciliation, and hard grid limits (`test_independent_validator_catches_all_violations`) | PASS |
| QA-06 | Lexicographic secondary objective (start deviation) | Fixes optimal `Pmax*` within `1e-3 kW` tolerance and minimizes deviation from preferred/original start times (`secondary_applied=true` across all 3 scenarios) | PASS |
| QA-07 | Database schema, Alembic migration & idempotent persistence | Added `optimization_runs` table (`db_models.py` + Alembic `0005`); SQLite FK check, double-upsert idempotency, and round-trip `fetch_optimization_run` verified | PASS |

---

## 2. Observed Real-Scenario Optimization Results (`2014-07-22`, Simulated Fleets)

| Scenario | Devices | Binary Vars | Constraints | Status | Original Peak (kW) | Optimized Peak (kW) | Peak Reduction (kW / %) | Energy Preserved | Primary / Secondary Solve (s) |
|---|---:|---:|---:|---|---:|---:|---:|---|---:|
| `low` | 30 | 294 | 167 | `optimal` | 367,036.32 | 365,774.41 | `-1,261.91 kW` (`0.344%`) | `True` | `0.0175s` / `0.0137s` |
| `medium` | 60 | 562 | 292 | `optimal` | 368,120.98 | 365,774.41 | `-2,346.57 kW` (`0.637%`) | `True` | `0.0251s` / `0.0180s` |
| `high` | 100 | 940 | 435 | `optimal` | 369,733.25 | 365,774.41 | `-3,958.84 kW` (`1.071%`) | `True` | `0.0352s` / `0.0242s` |

> [!NOTE]
> Under the simulated `2014-07-22` scenarios (`low`/`medium`/`high`), MILP cleanly shifted all peak-coincident simulated flexible loads off the `16:00` background peak, reducing combined peak load down to the unshiftable background peak floor (`365,774.41 kW`) while preserving 100% of flexible energy.

---

## 3. Execution Commands & Verification Summary

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
uv run python scripts/run_optimization.py --scenario-json reports/scenarios/scenario_low_2014_07_22.json
uv run python scripts/run_optimization.py --scenario-json reports/scenarios/scenario_medium_2014_07_22.json
uv run python scripts/run_optimization.py --scenario-json reports/scenarios/scenario_high_2014_07_22.json
```

- `uv run ruff check .` -> `All checks passed!`
- `uv run ruff format --check .` -> `134 files already formatted`
- `uv run pytest -m unit -v` -> **`180 passed, 2 deselected, 1418 warnings in 33.54s`** (all 5 tests in `tests/unit/test_milp_optimization.py` passed; warnings are PuLP `3.3.2` upstream deprecation notices; 2 live-Docker PostgreSQL integration tests remain deselected under `-m unit`)
- MILP optimization reports saved in `reports/optimization/` (`milp_{low,medium,high}_2014_07_22.{json,md}`).
