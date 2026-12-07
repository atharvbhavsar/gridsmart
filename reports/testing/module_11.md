# Independent QA Report — Module 11: Flexible Load Modelling

- **Module Name:** Module 11 — Flexible Load Modelling
- **Date:** 2026-12-06
- **Config Used:** `configs/devices.yaml` (`random_seed=42`, scenarios `low` / `medium` / `high`)
- **Final Module Status:** **PASS**

---

## 1. Independent QA Checklist Verified

| QA Check | Requirement | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| QA-01 | Validated schemas covering all 4 device types and 11 properties | `FlexibleDevice` enforces `device_id`, `device_type` (`ev_charger`, `washing_machine`, `water_heater`, `water_pump`), `rated_power_kw`, `required_energy_kwh`, `required_duration_hours`, `earliest_start_time`, `completion_deadline`, `allowed_intervals`, `interruptible`, `original_schedule`, `enabled`, plus `is_simulated=true` and `constant_power_assumption=true` (`test_flexible_device_schema_constraints`) | PASS |
| QA-02 | Baseline schedules satisfy availability, energy, and continuity rules | Validator rejects out-of-window slots, active duration mismatches, non-contiguous non-interruptible runs, energy mismatches, and nonzero disabled schedules | PASS |
| QA-03 | Reproducible `low`, `medium`, `high` scenarios with overnight windows | Identical `random_seed=42` yields byte-identical `FlexibleLoadScenario` outputs; `low` (`30`), `medium` (`60`), `high` (`100`) scale monotonically in flexible kWh; overnight clock windows present (`test_scenario_reproducibility_levels_overnight_and_no_double_counting`) | PASS |
| QA-04 | Zero double counting (`original = background + flexible`) | `FlexibleLoadScenario` enforces `sum_i profile[i][h] == flexible[h]` and `background[h] + flexible[h] == original[h]` across all 24 hours; disabled devices stay strictly `0.0 kW` | PASS |
| QA-05 | Database tables, Alembic migration & idempotent persistence | `simulation_scenarios` and `simulated_devices` added to `db_models.py` and Alembic `0004`; SQLite FK enforcement, double-upsert idempotency, and round-trip `fetch_flexible_scenario` passed (`test_scenario_db_persistence_fk_idempotency_and_alembic`) | PASS |
| QA-06 | Honest labeling & constant-power assumption documented | Every scenario/device explicitly sets `is_simulated=true` and documents the v1 constant-rated-power assumption in configs, schemas, DB records, and reports | PASS |

---

## 2. Generated Scenarios Summary (`2014-07-22` Background Replay)

| Scenario | Seed | Devices | Enabled | Background (kWh) | Flexible (kWh) | Original Total (kWh) | Background Peak (kW) | Original Peak (kW) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `low` | 42 | 30 | 29 | 6,008,940.52 | 18,173.96 | 6,027,114.48 | 365,774.41 | 367,036.32 |
| `medium` | 42 | 60 | 57 | 6,008,940.52 | 36,306.67 | 6,045,247.19 | 365,774.41 | 368,120.98 |
| `high` | 42 | 100 | 93 | 6,008,940.52 | 61,050.80 | 6,069,991.32 | 365,774.41 | 369,733.25 |

---

## 3. Execution Commands & Verification Summary

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m unit -v
uv run python scripts/generate_device_scenarios.py --forecast-json reports/forecast_engine/example_forecast_2014_07_22.json
```

- `uv run ruff check .` -> `All checks passed!`
- `uv run ruff format --check .` -> `123 files already formatted`
- `uv run pytest -m unit -v` -> **`175 passed, 2 deselected in 33.77s`** (all 5 tests in `tests/unit/test_flexible_loads.py` passed; 2 live-Docker PostgreSQL integration tests deselected under `-m unit` because Docker is stopped in this environment)
- Scenario artifacts persisted in `reports/scenarios/` (`scenario_{low,medium,high}_2014_07_22.json`, `device_profiles_2014_07_22.csv`, `scenario_summary_2014_07_22.md`).
