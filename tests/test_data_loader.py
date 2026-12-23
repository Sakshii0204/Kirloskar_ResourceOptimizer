"""Unit tests for data_loader module."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from resource_optimizer.data_loader import (
    DataLoadError,
    load_data,
    load_engineers,
    load_orders,
)
from resource_optimizer.models import REQUIRED_TASK_SEQUENCE

SAMPLE_DATA_PATH = ROOT_DIR / "data" / "sample_data.json"


def test_load_all_four_customer_orders() -> None:
    """Verify all four customer orders and their exact attributes load from sample_data.json."""
    orders = load_orders(SAMPLE_DATA_PATH)
    assert len(orders) == 4

    orders_by_id = {order.order_id: order for order in orders}
    assert set(orders_by_id.keys()) == {"ORD-101", "ORD-102", "ORD-103", "ORD-104"}

    assert orders_by_id["ORD-101"].chiller_capacity_tr == 50
    assert orders_by_id["ORD-101"].priority == "Medium"
    assert orders_by_id["ORD-101"].weight == 1
    assert orders_by_id["ORD-101"].due_day == 10

    assert orders_by_id["ORD-102"].chiller_capacity_tr == 200
    assert orders_by_id["ORD-102"].priority == "High"
    assert orders_by_id["ORD-102"].weight == 2
    assert orders_by_id["ORD-102"].due_day == 12

    assert orders_by_id["ORD-103"].chiller_capacity_tr == 500
    assert orders_by_id["ORD-103"].priority == "Critical"
    assert orders_by_id["ORD-103"].weight == 4
    assert orders_by_id["ORD-103"].due_day == 16

    assert orders_by_id["ORD-104"].chiller_capacity_tr == 100
    assert orders_by_id["ORD-104"].priority == "Medium"
    assert orders_by_id["ORD-104"].weight == 1
    assert orders_by_id["ORD-104"].due_day == 15


def test_load_task_durations_and_sequence() -> None:
    """Verify each loaded order has the five sequential tasks with exact durations."""
    orders = load_orders(SAMPLE_DATA_PATH)
    expected_durations = {
        "ORD-101": [1, 2, 2, 1, 1],
        "ORD-102": [2, 3, 3, 2, 2],
        "ORD-103": [3, 4, 4, 3, 3],
        "ORD-104": [2, 2, 2, 2, 1],
    }

    for order in orders:
        assert [t.task_name for t in order.tasks] == list(REQUIRED_TASK_SEQUENCE)
        assert [t.duration_days for t in order.tasks] == expected_durations[order.order_id]
        assert [t.sequence_order for t in order.tasks] == [1, 2, 3, 4, 5]


def test_load_all_five_engineers() -> None:
    """Verify all five engineers and their skills load accurately."""
    engineers = load_engineers(SAMPLE_DATA_PATH)
    assert len(engineers) == 5

    eng_by_id = {eng.engineer_id: eng for eng in engineers}
    assert set(eng_by_id.keys()) == {"E1", "E2", "E3", "E4", "E5"}

    assert eng_by_id["E1"].name == "Anil"
    assert eng_by_id["E1"].primary_skills == ["Thermal Sizing"]
    assert eng_by_id["E1"].secondary_skills == []

    assert eng_by_id["E2"].name == "Priya"
    assert eng_by_id["E2"].primary_skills == ["3D CAD Modeling", "Sheet Metal & Piping"]
    assert eng_by_id["E2"].secondary_skills == ["2D Manufacturing Drawings"]
    assert eng_by_id["E2"].secondary_speed == 0.8

    assert eng_by_id["E3"].name == "Rohan"
    assert eng_by_id["E3"].primary_skills == ["3D CAD Modeling", "Sheet Metal & Piping"]
    assert eng_by_id["E3"].secondary_skills == ["Thermal Sizing"]
    assert eng_by_id["E3"].skill_restrictions == {"Thermal Sizing": {"max_capacity_tr": 200}}

    assert eng_by_id["E4"].name == "Sneha"
    assert eng_by_id["E4"].primary_skills == ["2D Manufacturing Drawings"]
    assert eng_by_id["E4"].secondary_skills == ["Sheet Metal & Piping"]

    assert eng_by_id["E5"].name == "Vikram"
    assert eng_by_id["E5"].primary_skills == ["Electrical & PLC"]
    assert eng_by_id["E5"].secondary_skills == []


def test_load_complete_dataset() -> None:
    """Verify load_data returns planning_start_day, orders, and engineers."""
    dataset = load_data(SAMPLE_DATA_PATH)
    assert dataset.planning_start_day == 1
    assert len(dataset.orders) == 4
    assert len(dataset.engineers) == 5
    assert dataset.required_task_sequence == REQUIRED_TASK_SEQUENCE


def test_missing_file_raises_data_load_error(tmp_path: Path) -> None:
    """Verify missing input file raises a clear DataLoadError."""
    missing_path = tmp_path / "does_not_exist.json"
    with pytest.raises(DataLoadError, match="not found"):
        load_data(missing_path)


def test_malformed_json_raises_data_load_error(tmp_path: Path) -> None:
    """Verify malformed JSON raises DataLoadError."""
    bad_file = tmp_path / "malformed.json"
    bad_file.write_text("{invalid json", encoding="utf-8")
    with pytest.raises(DataLoadError, match="Malformed JSON"):
        load_data(bad_file)


def test_missing_required_fields_raises_data_load_error(tmp_path: Path) -> None:
    """Verify JSON missing required keys raises DataLoadError."""
    incomplete = tmp_path / "incomplete.json"
    incomplete.write_text(json.dumps({"orders": [{"order_id": "ORD-1"}]}), encoding="utf-8")
    with pytest.raises(DataLoadError):
        load_orders(incomplete)
