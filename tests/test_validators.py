"""Unit tests for validators module."""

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
from resource_optimizer.models import Engineer
from resource_optimizer.validators import (
    ValidationError,
    validate_dataset,
    validate_engineers,
    validate_orders,
)

SAMPLE_DATA_PATH = ROOT_DIR / "data" / "sample_data.json"


def test_sample_dataset_passes_validation() -> None:
    """Verify the official sample_data.json passes all validation rules."""
    dataset = load_data(SAMPLE_DATA_PATH)
    validate_dataset(dataset)


def test_duplicate_order_id_fails() -> None:
    """Verify duplicate order IDs are rejected."""
    dataset = load_data(SAMPLE_DATA_PATH)
    orders = copy.deepcopy(dataset.orders)
    orders[1].order_id = orders[0].order_id
    with pytest.raises(ValidationError, match="Duplicate order_id"):
        validate_orders(orders)


def test_duplicate_engineer_id_fails() -> None:
    """Verify duplicate engineer IDs are rejected."""
    dataset = load_data(SAMPLE_DATA_PATH)
    engineers = copy.deepcopy(dataset.engineers)
    engineers[1].engineer_id = engineers[0].engineer_id
    with pytest.raises(ValidationError, match="Duplicate engineer_id"):
        validate_engineers(engineers)


def test_invalid_priority_fails() -> None:
    """Verify unknown priority value is rejected."""
    dataset = load_data(SAMPLE_DATA_PATH)
    orders = copy.deepcopy(dataset.orders)
    orders[0].priority = "Urgent"
    with pytest.raises(ValidationError, match="invalid priority"):
        validate_orders(orders)


def test_non_positive_capacity_and_duration_fail() -> None:
    """Verify non-positive chiller capacity and task duration are rejected."""
    dataset = load_data(SAMPLE_DATA_PATH)
    orders = copy.deepcopy(dataset.orders)
    orders[0].chiller_capacity_tr = 0
    with pytest.raises(ValidationError, match="chiller_capacity_tr must be positive"):
        validate_orders(orders)

    orders = copy.deepcopy(dataset.orders)
    first_task = orders[0].tasks[0]
    orders[0].tasks[0] = type(first_task)(
        task_name=first_task.task_name,
        duration_days=-1,
        sequence_order=first_task.sequence_order,
        order_id=first_task.order_id,
    )
    with pytest.raises(ValidationError, match="duration_days must be positive"):
        validate_orders(orders)


def test_invalid_due_date_fails() -> None:
    """Verify due_day earlier than planning_start_day is rejected."""
    dataset = load_data(SAMPLE_DATA_PATH)
    orders = copy.deepcopy(dataset.orders)
    orders[0].due_day = 0
    with pytest.raises(ValidationError, match="due_day"):
        validate_orders(orders, planning_start_day=1)


def test_workflow_completeness_and_ordering() -> None:
    """Verify missing stages or out-of-order tasks fail validation."""
    dataset = load_data(SAMPLE_DATA_PATH)

    # Missing a stage
    incomplete_orders = copy.deepcopy(dataset.orders)
    incomplete_orders[0].tasks.pop()
    with pytest.raises(ValidationError, match="expected 5 workflow tasks"):
        validate_orders(incomplete_orders)

    # Swapped task order
    swapped_orders = copy.deepcopy(dataset.orders)
    swapped_orders[0].tasks[0], swapped_orders[0].tasks[1] = (
        swapped_orders[0].tasks[1],
        swapped_orders[0].tasks[0],
    )
    with pytest.raises(ValidationError, match="expected 'Thermal Sizing'"):
        validate_orders(swapped_orders)


def test_invalid_engineer_skill_definition_fails() -> None:
    """Verify unknown skills or missing secondary_speed fail validation."""
    bad_eng = Engineer(
        engineer_id="E99",
        name="Test",
        role="Test",
        primary_skills=["Unknown Skill"],
        primary_speed=1.0,
        secondary_skills=["Thermal Sizing"],
        secondary_speed=None,
    )
    with pytest.raises(ValidationError) as exc_info:
        validate_engineers([bad_eng])
    message = str(exc_info.value)
    assert "unknown primary skill" in message
    assert "secondary_speed must be positive" in message
