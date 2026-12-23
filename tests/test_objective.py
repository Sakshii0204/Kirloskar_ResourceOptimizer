"""Unit tests for CP-SAT weighted tardiness objective."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from resource_optimizer.data_loader import load_data
from resource_optimizer.metrics import calculate_order_weighted_tardiness
from resource_optimizer.scheduler import OrderCompletionSummary, solve_schedule

SAMPLE_DATA_PATH = ROOT_DIR / "data" / "sample_data.json"


def test_weighted_tardiness_formula_exact() -> None:
    """Verify weighted tardiness = SUM(weight * max(0, completion_day - due_day))."""
    summaries = [
        OrderCompletionSummary("ORD-1", 50, "Medium", 1, 10, 8.0, 0.0, 0.0),
        OrderCompletionSummary("ORD-2", 200, "High", 2, 12, 13.5, 1.5, 3.0),
        OrderCompletionSummary("ORD-3", 500, "Critical", 4, 16, 17.0, 1.0, 4.0),
    ]
    assert calculate_order_weighted_tardiness(summaries) == 7.0


def test_solver_objective_matches_order_summaries() -> None:
    """Verify CP-SAT objective value equals independent weighted tardiness sum."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)

    recomputed = calculate_order_weighted_tardiness(result.order_summaries)
    assert result.objective_value == recomputed
    assert result.solver_status in ("OPTIMAL", "FEASIBLE")
    if result.is_optimal:
        assert result.solver_status == "OPTIMAL"
        assert result.objective_value == result.best_objective_bound
