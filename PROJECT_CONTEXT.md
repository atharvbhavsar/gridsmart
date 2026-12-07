
# MASTER PROJECT PRD — GRIDSMART

## 1. Project identity

Project Name: GridSmart – Energy Demand Forecasting & Peak Optimisation

Project Type: Industry-oriented intelligent energy management and optimization system.

Current Status: Starting from scratch. There is no existing implementation, trained model, cleaned dataset, backend or frontend.

## 2. Your role

Act as a senior software engineer, data engineer, machine learning engineer and technical architect.

You are responsible for implementing the assigned module with production-quality code, proper testing, documentation, reproducibility and error handling.

Do not implement unrelated modules unless explicitly instructed.

## 3. Problem statement

Electricity demand changes throughout the day. During peak-demand periods, multiple electrical devices consume electricity simultaneously, increasing maximum power demand.

The objective is to predict electricity demand for the next 24 hours and optimize the operating schedules of flexible electrical devices to reduce peak demand while satisfying all device and user constraints.

## 4. Project objectives

- Collect and process real historical electricity consumption data.
- Handle raw and unclean data correctly.
- Build a reproducible data engineering pipeline.
- Predict electricity demand for the next 24 hours.
- Identify peak-demand periods and potential capacity violations.
- Model flexible electrical appliances and their operational constraints.
- Generate optimized device schedules using mathematical optimization.
- Compare original and optimized electricity demand.
- Measure forecasting accuracy and peak-demand reduction.
- Provide an interactive web-based dashboard.

## 5. Project scope

The initial version is a software-based energy management simulator using real historical background electricity demand and separately simulated flexible electrical devices.

Do not claim that simulated results represent measured physical electricity savings.

Physical IoT devices and live grid control are outside the initial scope.

## 6. Approved technology stack

- Python: Core programming and data processing.
- Pandas and NumPy: Data processing.
- PostgreSQL: Persistent data storage.
- SQLAlchemy and Alembic: Database access and migrations.
- Scikit-learn: Machine learning utilities and baseline models.
- XGBoost: Primary forecasting candidate.
- PuLP and HiGHS: MILP optimization.
- FastAPI and Pydantic: Backend and API validation.
- React and TypeScript: Frontend.
- Tailwind CSS: Styling.
- Recharts: Data visualization.
- Pytest: Python testing.
- Vitest and Playwright: Frontend and end-to-end testing.
- Ruff: Python linting and formatting.
- Git and GitHub: Version control.
- Docker and Docker Compose: Deployment.
- GitHub Actions: Automated quality checks.

Do not introduce additional technologies without explaining the need and documenting the decision.

## 7. Initial dataset

Primary dataset: UCI ElectricityLoadDiagrams20112014.

Source:
https://archive.ics.uci.edu/dataset/321/electricityloaddiagrams20112014

Use the official source and verify its documentation before processing.

Preserve the original raw files without modification.

Select customers with sufficiently reliable and continuous measurements using documented selection rules.

Aggregate selected customers to create a simulated community demand profile.

Do not invent the customers' building type, geographic location or appliance-level consumption.

## 8. Technical requirements

- Forecasting horizon: 24 hours.
- Initial forecasting resolution: One hour.
- Electricity power unit: kW.
- Electricity energy unit: kWh.
- Optimization objective: Minimize maximum hourly electricity demand.
- Flexible devices: EV chargers, washing machines, water heaters and pumps.
- Device constraints: Power, energy, operating duration, allowed time windows, deadlines and continuity where applicable.
- Forecast evaluation: Chronological validation and testing without future data leakage.
- Optimization evaluation: Compare unoptimized, greedy and MILP schedules.

## 9. Core business rules

- Never silently modify raw datasets.
- Never use future information during model training or forecasting.
- Never randomly split time-series data for the main evaluation.
- Never fabricate data quality, forecasting accuracy or optimization results.
- Never hardcode dashboard metrics and claim them as calculated results.
- Never count flexible electrical loads twice.
- Preserve required device energy consumption during load shifting.
- Enforce all device constraints.
- Report infeasible optimization problems explicitly.
- Maintain consistent units, timestamps and dataset versions.
- Distinguish real observations, predictions and simulated values.

## 10. Industry-oriented engineering standards

All modules must include:

- Modular and reusable code.
- Clear function and variable names.
- Type hints where appropriate.
- Input validation.
- Meaningful exceptions.
- Structured logging.
- Configuration management.
- Automated tests.
- Reproducible execution commands.
- Documentation.
- Security considerations.
- Handling of edge cases and failures.

Secrets must not be committed to Git.

Use environment variables for credentials.

Pin or lock compatible dependency versions.

Do not suppress errors merely to make tests pass.

## 11. Development process

Before implementing each task:

1. Read PROJECT_CONTEXT.md.
2. Read the assigned module PRD.
3. Inspect the existing repository and completed modules.
4. Identify inputs, outputs and dependencies.
5. Explain the implementation plan briefly.
6. Implement only the assigned scope.
7. Write automated tests.
8. Run relevant tests and quality checks.
9. Fix identified problems.
10. Produce an implementation and verification report.

## 12. Definition of done

A module is complete only when:

- All required functionality is implemented.
- Acceptance criteria are satisfied.
- Automated tests have actually been executed.
- No unresolved critical defects remain.
- The documentation matches the implementation.
- The module can be reproduced by another developer.
- Inputs and outputs are compatible with dependent modules.
- Any remaining limitations are clearly documented.

Do not claim completion if testing could not be executed.

## 13. Final project outputs

The completed system must provide:

- Historical demand visualization.
- A 24-hour electricity demand forecast.
- Peak-demand identification.
- Flexible appliance management.
- Optimized device operating schedules.
- Original versus optimized demand comparison.
- Forecasting accuracy metrics.
- Peak-reduction percentage.
- Energy conservation verification.
- Optimization feasibility and runtime.
- Downloadable experimental results.

## 14. Development targets

- Forecast horizon: 24 hours.
- Forecasting WAPE: Target below 10%, subject to empirical validation.
- Forecasting performance: Improve upon seasonal naive baseline where possible.
- Peak reduction: Target 10–25% in suitable flexibility scenarios, not a guaranteed result.
- Device constraint violations: Zero in accepted schedules.
- Required device energy delivered: 100% in feasible schedules.
- Energy conservation: Within documented numerical tolerance.
- Solver runtime: Target below 30 seconds for the defined initial benchmark scenario.

Report actual results honestly even if targets are not achieved.

## 15. Initial instruction

Understand this complete project context.

Create or update PROJECT_CONTEXT.md with the approved requirements.

Inspect the current workspace without inventing any existing files.

Do not start implementing forecasting, optimization or frontend components yet.

Follow the individual module PRDs in the specified dependency order.
