"""CLI script for Module 12 MILP peak load optimization (PuLP + HiGHS)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gridsmart.config import LoggingConfig, get_settings
from gridsmart.db import create_db_engine
from gridsmart.exceptions import GridSmartError
from gridsmart.logging import configure_logging, get_logger
from gridsmart.optimization.device_schemas import FlexibleLoadScenario
from gridsmart.optimization.milp_config import load_optimization_settings
from gridsmart.optimization.milp_optimizer import optimize_peak_load
from gridsmart.optimization.milp_schemas import OptimizationResult
from gridsmart.optimization.optimization_store import save_optimization_run


def _render_opt_summary_md(res: OptimizationResult) -> str:
    lines = [
        "# Module 12 — MILP Peak Load Optimization Report",
        "",
        f"- **Scenario**: `{res.scenario_level}` (`{res.scenario_id}`)",
        f"- **Solver Status**: `{res.status}` (`solver={res.diagnostics.solver_name}`, "
        f"`valid={res.is_valid_schedule}`)",
        f"- **Formulation Dimensions**: {res.diagnostics.binary_variable_count} binary vars, "
        f"{res.diagnostics.constraint_count} constraints",
        f"- **Solve Time**: Primary {res.diagnostics.solve_time_seconds:.4f}s | "
        f"Secondary {res.diagnostics.secondary_solve_time_seconds:.4f}s "
        f"(applied={res.diagnostics.secondary_applied})",
        f"- **Original Peak**: {res.original_peak_kw:,.2f} kW",
        f"- **Optimized Peak**: {res.optimized_peak_kw:,.2f} kW"
        if res.optimized_peak_kw is not None
        else "- **Optimized Peak**: N/A",
        f"- **Peak Reduction**: {res.peak_reduction_kw:,.2f} kW ({res.peak_reduction_pct:.3f}%)"
        if res.peak_reduction_kw is not None
        else "- **Peak Reduction**: N/A",
        f"- **Flexible Energy Preserved**: `{res.flexible_energy_preserved}`",
        "",
        f"> {res.formulation_assumptions}",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Solve MILP peak-load minimization for one or more FlexibleLoadScenario JSON files."""
    parser = argparse.ArgumentParser(
        description="Run Module 12 PuLP + HiGHS MILP peak load optimization."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to optimization YAML config (defaults to configs/optimization.yaml).",
    )
    parser.add_argument(
        "--scenario-json",
        type=Path,
        required=True,
        help="Path to saved FlexibleLoadScenario JSON from Module 11.",
    )
    parser.add_argument(
        "--hard-capacity-kw",
        type=float,
        default=None,
        help="Optional hard grid capacity cap (kW) override.",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional output path to save OptimizationResult JSON.",
    )
    parser.add_argument(
        "--save-db",
        action="store_true",
        help="Persist OptimizationResult to PostgreSQL.",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_optimization_settings(args.config)
    except GridSmartError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(
        LoggingConfig(level="INFO", format="json", include_timestamp=True),
        log_file=settings.outputs.log_file,
    )
    logger = get_logger("scripts.run_optimization")

    try:
        if not args.scenario_json.exists():
            raise FileNotFoundError(f"Scenario JSON not found: {args.scenario_json}")
        scenario = FlexibleLoadScenario.model_validate_json(
            args.scenario_json.read_text(encoding="utf-8")
        )
        res = optimize_peak_load(
            scenario,
            settings,
            hard_capacity_override_kw=args.hard_capacity_kw,
        )

        settings.outputs.report_dir.mkdir(parents=True, exist_ok=True)
        origin_tag = scenario.forecast_origin.strftime("%Y_%m_%d")
        out_json = args.output_json or (
            settings.outputs.report_dir / f"milp_{scenario.scenario_level}_{origin_tag}.json"
        )
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(res.model_dump_json(indent=2), encoding="utf-8")

        out_md = out_json.with_suffix(".md")
        out_md.write_text(_render_opt_summary_md(res), encoding="utf-8")

        if args.save_db:
            db_engine = create_db_engine(get_settings().database)
            try:
                save_optimization_run(db_engine, res)
            finally:
                db_engine.dispose()

        logger.info(
            "cli_optimization_completed",
            extra={
                "optimization_id": res.optimization_id,
                "status": res.status,
                "original_peak_kw": res.original_peak_kw,
                "optimized_peak_kw": res.optimized_peak_kw,
                "peak_reduction_kw": res.peak_reduction_kw,
            },
        )
        return 0
    except (GridSmartError, FileNotFoundError, ValueError) as exc:
        logger.error("CLI optimization failed", extra={"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
