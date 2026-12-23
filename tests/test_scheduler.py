"""Unit tests for scheduler execution and failure handling."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from resource_optimizer.data_loader import load_data
from resource_optimizer.scheduler import SchedulingError, solve_schedule

SAMPLE_DATA_PATH = ROOT_DIR / "data" / "sample_data.json"


def test_scenario1_solves_optimally() -> None:
    """Verify Scenario 1 baseline solves to OPTIMAL status."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)

    assert result.solver_status == "OPTIMAL"
    assert result.is_optimal is True
    assert len(result.scheduled_tasks) == 20
    assert len(result.order_summaries) == 4


def test_infeasible_or_unassigned_skill_raises_clear_error() -> None:
    """Verify missing skill coverage raises a clear ValueError/SchedulingError."""
    dataset = load_data(SAMPLE_DATA_PATH)
    broken_dataset = copy.deepcopy(dataset)
    # Remove Vikram (E5), leaving Electrical & PLC with zero qualified engineers
    broken_dataset.engineers = [e for e in broken_dataset.engineers if e.engineer_id != "E5"]

    with pytest.raises((ValueError, SchedulingError), match="No eligible engineer"):
        solve_schedule(broken_dataset)


def test_scenario1_is_deterministic_across_repeated_runs() -> None:
    """Verify repeated Scenario 1 solves produce identical schedules and objectives."""
    dataset = load_data(SAMPLE_DATA_PATH)
    run1 = solve_schedule(dataset)
    run2 = solve_schedule(dataset)

    assert run1.objective_value == run2.objective_value
    assert run1.makespan_days == run2.makespan_days
    assert run1.scheduled_tasks == run2.scheduled_tasks
    assert run1.order_summaries == run2.order_summaries
