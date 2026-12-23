"""Data loading utilities for reading customer orders and engineer records from JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import (
    REQUIRED_TASK_SEQUENCE,
    CustomerOrder,
    Engineer,
    EngineeringTask,
    ResourceDataset,
)


class DataLoadError(Exception):
    """Raised when input data cannot be read or parsed."""


def _read_json_file(file_path: str | Path) -> dict[str, Any]:
    """Read and parse a JSON file, raising DataLoadError on missing or malformed input."""
    path = Path(file_path)
    if not path.exists():
        raise DataLoadError(f"Input data file not found: {path}")
    if not path.is_file():
        raise DataLoadError(f"Input path is not a file: {path}")

    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DataLoadError(f"Failed to read input file {path}: {exc}") from exc

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise DataLoadError(f"Malformed JSON in {path}: {exc}") from exc

    if not isinstance(payload, dict):
        raise DataLoadError(f"Expected top-level JSON object in {path}, got {type(payload).__name__}.")

    return payload


def _parse_task(raw_task: dict[str, Any], order_id: str) -> EngineeringTask:
    """Parse a single task dictionary into an EngineeringTask instance."""
    required_keys = ("task_name", "duration_days", "sequence_order")
    for key in required_keys:
        if key not in raw_task:
            raise DataLoadError(f"Order '{order_id}' task is missing required field '{key}'.")

    return EngineeringTask(
        task_name=str(raw_task["task_name"]),
        duration_days=float(raw_task["duration_days"]),
        sequence_order=int(raw_task["sequence_order"]),
        order_id=order_id,
    )


def _parse_order(raw_order: dict[str, Any]) -> CustomerOrder:
    """Parse a single order dictionary into a CustomerOrder instance."""
    required_keys = ("order_id", "chiller_capacity_tr", "priority", "weight", "due_day", "tasks")
    for key in required_keys:
        if key not in raw_order:
            raise DataLoadError(f"Order entry is missing required field '{key}'.")

    order_id = str(raw_order["order_id"])
    raw_tasks = raw_order["tasks"]
    if not isinstance(raw_tasks, list):
        raise DataLoadError(f"Order '{order_id}' field 'tasks' must be a list.")

    tasks = [_parse_task(item, order_id) for item in raw_tasks]
    return CustomerOrder(
        order_id=order_id,
        chiller_capacity_tr=float(raw_order["chiller_capacity_tr"]),
        priority=str(raw_order["priority"]),
        weight=int(raw_order["weight"]),
        due_day=int(raw_order["due_day"]),
        tasks=tasks,
    )


def _parse_engineer(raw_eng: dict[str, Any]) -> Engineer:
    """Parse a single engineer dictionary into an Engineer instance."""
    required_keys = ("engineer_id", "name", "role", "primary_skills")
    for key in required_keys:
        if key not in raw_eng:
            raise DataLoadError(f"Engineer entry is missing required field '{key}'.")

    secondary_speed = raw_eng.get("secondary_speed")
    return Engineer(
        engineer_id=str(raw_eng["engineer_id"]),
        name=str(raw_eng["name"]),
        role=str(raw_eng["role"]),
        primary_skills=[str(s) for s in raw_eng.get("primary_skills", [])],
        primary_speed=float(raw_eng.get("primary_speed", 1.0)),
        secondary_skills=[str(s) for s in raw_eng.get("secondary_skills", [])],
        secondary_speed=float(secondary_speed) if secondary_speed is not None else None,
        skill_restrictions=dict(raw_eng.get("skill_restrictions", {})),
        notes=str(raw_eng.get("notes", "")),
    )


def load_orders(file_path: str | Path) -> list[CustomerOrder]:
    """Load customer orders from the specified JSON file."""
    payload = _read_json_file(file_path)
    raw_orders = payload.get("orders")
    if not isinstance(raw_orders, list):
        raise DataLoadError("Input JSON must contain an 'orders' list.")
    try:
        return [_parse_order(item) for item in raw_orders]
    except (TypeError, ValueError) as exc:
        raise DataLoadError(f"Invalid order field value: {exc}") from exc


def load_engineers(file_path: str | Path) -> list[Engineer]:
    """Load engineering team records from the specified JSON file."""
    payload = _read_json_file(file_path)
    raw_engineers = payload.get("engineers")
    if not isinstance(raw_engineers, list):
        raise DataLoadError("Input JSON must contain an 'engineers' list.")
    try:
        return [_parse_engineer(item) for item in raw_engineers]
    except (TypeError, ValueError) as exc:
        raise DataLoadError(f"Invalid engineer field value: {exc}") from exc


def load_data(file_path: str | Path) -> ResourceDataset:
    """Load the complete Phase 1 dataset (planning start, orders, and engineers)."""
    payload = _read_json_file(file_path)

    planning_start_day = payload.get("planning_start_day", 1)
    raw_sequence = payload.get("required_task_sequence", list(REQUIRED_TASK_SEQUENCE))

    raw_orders = payload.get("orders")
    if not isinstance(raw_orders, list):
        raise DataLoadError("Input JSON must contain an 'orders' list.")

    raw_engineers = payload.get("engineers")
    if not isinstance(raw_engineers, list):
        raise DataLoadError("Input JSON must contain an 'engineers' list.")

    try:
        orders = [_parse_order(item) for item in raw_orders]
        engineers = [_parse_engineer(item) for item in raw_engineers]
        return ResourceDataset(
            planning_start_day=int(planning_start_day),
            orders=orders,
            engineers=engineers,
            required_task_sequence=tuple(str(s) for s in raw_sequence),
        )
    except (TypeError, ValueError) as exc:
        raise DataLoadError(f"Invalid value in dataset: {exc}") from exc
