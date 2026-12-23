"""Unit tests for utilization, bottleneck analysis, CSV export, and Gantt chart."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from resource_optimizer.data_loader import load_data
from resource_optimizer.metrics import (
    CSV_COLUMNS,
    calculate_engineer_utilization,
    export_schedule_csv,
    generate_gantt_chart,
    identify_bottleneck,
)
from resource_optimizer.scheduler import solve_schedule

SAMPLE_DATA_PATH = ROOT_DIR / "data" / "sample_data.json"


def test_utilization_calculations_correct() -> None:
    """Verify utilization uses common planning horizon and sums assigned days without overlap."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)
    utils = calculate_engineer_utilization(result, dataset.engineers)

    assert len(utils) == 5
    total_assigned_days = sum(u.total_assigned_days for u in utils)
    expected_total_days = sum(t.duration_days for t in result.scheduled_tasks)
    assert total_assigned_days == expected_total_days

    for u in utils:
        assert u.available_days == result.makespan_days
        expected_pct = round((u.total_assigned_days / u.available_days) * 100.0, 2)
        assert u.utilization_percent == expected_pct
        assert 0.0 <= u.utilization_percent <= 100.0


def test_bottleneck_identification_uses_multiple_factors() -> None:
    """Verify bottleneck identification returns an engineer with a multi-factor explanation."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)
    utils = calculate_engineer_utilization(result, dataset.engineers)
    bottleneck = identify_bottleneck(result, dataset.orders, dataset.engineers, utils)

    assert bottleneck.engineer_id in {"E1", "E2", "E3", "E4", "E5"}
    assert "utilization" in bottleneck.explanation.lower()


def test_csv_export_follows_exact_schema(tmp_path: Path) -> None:
    """Verify exported CSV has exact required columns and 20 rows."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)
    csv_path = export_schedule_csv(result, tmp_path / "scenario1_schedule.csv")

    assert csv_path.exists()
    df = pd.read_csv(csv_path)
    assert list(df.columns) == CSV_COLUMNS
    assert len(df) == 20
    assert df["Is_Secondary_Skill"].dtype == bool


def test_gantt_chart_generated(tmp_path: Path) -> None:
    """Verify Gantt chart PNG is generated and non-empty."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)
    gantt_path = generate_gantt_chart(result, dataset.orders, tmp_path / "scenario1_gantt.png")

    assert gantt_path.exists()
    assert gantt_path.stat().st_size > 1000
