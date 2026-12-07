# Module 12 — MILP Peak Load Optimization Report

- **Scenario**: `medium` (`299e0b3c-63da-5c8e-9c8f-57171ce654fe`)
- **Solver Status**: `optimal` (`solver=HiGHS`, `valid=True`)
- **Formulation Dimensions**: 562 binary vars, 292 constraints
- **Solve Time**: Primary 0.0251s | Secondary 0.0180s (applied=True)
- **Original Peak**: 368,120.98 kW
- **Optimized Peak**: 365,774.41 kW
- **Peak Reduction**: 2,346.57 kW (0.637%)
- **Flexible Energy Preserved**: `True`

> Hourly constant rated_power_kw per active interval; discrete 1h scheduling grid; deterministic forecast background load B[t]; non-interruptible devices enforced via binary start-time variables; lexicographic secondary minimization of start deviation applied strictly within peak optimality tolerance.
