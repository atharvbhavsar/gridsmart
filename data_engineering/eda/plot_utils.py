"""Shared Matplotlib styling and 300-DPI export utilities for GridSmart EDA."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

COLORS = {
    "primary_blue": "#075985",
    "accent_blue": "#0369A1",
    "secondary_green": "#059669",
    "peak_orange": "#D97706",
    "quality_red": "#DC2626",
    "neutral_slate": "#64748B",
    "dark_text": "#0F172A",
    "grid_grey": "#E2E8F0",
    "bg_white": "#FFFFFF",
}


def apply_academic_style() -> None:
    """Configure clean white academic presentation Matplotlib defaults."""
    plt.rcParams.update(
        {
            "figure.facecolor": COLORS["bg_white"],
            "axes.facecolor": COLORS["bg_white"],
            "axes.edgecolor": "#CBD5E1",
            "axes.linewidth": 0.9,
            "axes.titlesize": 13,
            "axes.titleweight": "bold",
            "axes.titlecolor": COLORS["dark_text"],
            "axes.labelsize": 11,
            "axes.labelcolor": "#334155",
            "xtick.color": "#475569",
            "ytick.color": "#475569",
            "xtick.labelsize": 9.5,
            "ytick.labelsize": 9.5,
            "grid.color": COLORS["grid_grey"],
            "grid.linestyle": "--",
            "grid.linewidth": 0.6,
            "legend.frameon": True,
            "legend.facecolor": "#FFFFFF",
            "legend.edgecolor": "#E2E8F0",
            "legend.fontsize": 9.5,
            "font.family": "DejaVu Sans",
        }
    )


def save_figure(fig: plt.Figure, out_path: Path) -> str:
    """Save figure as crisp 300 DPI PNG and close figure cleanly."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(out_path)


def make_finding(
    *,
    graph_id: int,
    slug: str,
    title: str,
    question: str,
    purpose: str,
    columns_used: list[str],
    graph_path: str,
    metrics: dict[str, Any],
    interpretation: str,
    relevance: str,
    conclusion: str,
) -> dict[str, Any]:
    """Structured finding record for JSON + Markdown report + Notebook."""
    return {
        "graph_id": graph_id,
        "slug": slug,
        "title": title,
        "question": question,
        "purpose": purpose,
        "columns_used": columns_used,
        "graph_path": graph_path,
        "metrics": metrics,
        "interpretation": interpretation,
        "relevance": relevance,
        "conclusion": conclusion,
    }
