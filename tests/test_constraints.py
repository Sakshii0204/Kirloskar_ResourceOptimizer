"""Unit tests for CP-SAT scheduling constraints."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from resource_optimizer.constraints import compute_planning_horizon_half_days
from resource_optimizer.data_loader import load_data
from resource_optimizer.scheduler import solve_schedule
from resource_optimizer.skill_manager import (
    SkillType,
    calculate_effective_duration,
    get_skill_type,
    is_engineer_eligible,
)

SAMPLE_DATA_PATH = ROOT_DIR / "data" / "sample_data.json"


def test_every_task_assigned_exactly_once() -> None:
    """Verify all 20 tasks across the 4 orders are scheduled exactly once."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)

    assert len(result.scheduled_tasks) == 20
    keys = [(t.order_id, t.task_name) for t in result.scheduled_tasks]
    assert len(set(keys)) == 20


def test_all_assignments_are_skill_eligible_and_rohan_restricted() -> None:
    """Verify every assignment is skill-eligible and Rohan never gets >200 TR Thermal Sizing."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)

    eng_map = {e.engineer_id: e for e in dataset.engineers}
    order_map = {o.order_id: o for o in dataset.orders}

    for st in result.scheduled_tasks:
        eng = eng_map[st.assigned_engineer_id]
        order = order_map[st.order_id]
        assert is_engineer_eligible(eng, st.task_name, order.chiller_capacity_tr)
        if st.assigned_engineer_id == "E3" and st.task_name == "Thermal Sizing":
            assert order.chiller_capacity_tr <= 200


def test_no_overlapping_tasks_per_engineer() -> None:
    """Verify no engineer is assigned overlapping time intervals."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)

    tasks_by_eng: dict[str, list] = {}
    for st in result.scheduled_tasks:
        tasks_by_eng.setdefault(st.assigned_engineer_id, []).append(st)

    for eng_id, tasks in tasks_by_eng.items():
        sorted_tasks = sorted(tasks, key=lambda t: (t.start_half_days, t.end_half_days))
        for prev, nxt in zip(sorted_tasks, sorted_tasks[1:]):
            assert prev.end_half_days <= nxt.start_half_days, (
                f"Overlap for {eng_id}: {prev.order_id} {prev.task_name} "
                f"ends at {prev.end_day} > {nxt.order_id} {nxt.task_name} starts at {nxt.start_day}"
            )


def test_task_precedence_respected() -> None:
    """Verify sequential task precedence within every order."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)

    tasks_by_order: dict[str, list] = {}
    for st in result.scheduled_tasks:
        tasks_by_order.setdefault(st.order_id, []).append(st)

    for order_id, tasks in tasks_by_order.items():
        ordered = sorted(tasks, key=lambda t: t.sequence_order)
        assert [t.sequence_order for t in ordered] == [1, 2, 3, 4, 5]
        for prev, nxt in zip(ordered, ordered[1:]):
            assert prev.end_half_days <= nxt.start_half_days, (
                f"Precedence violated in {order_id}: {prev.task_name} ends {prev.end_day}, "
                f"{nxt.task_name} starts {nxt.start_day}"
            )


def test_secondary_skill_durations_in_schedule() -> None:
    """Verify scheduled durations match primary/secondary skill effective durations."""
    dataset = load_data(SAMPLE_DATA_PATH)
    result = solve_schedule(dataset)

    eng_map = {e.engineer_id: e for e in dataset.engineers}
    order_map = {o.order_id: o for o in dataset.orders}

    for st in result.scheduled_tasks:
        eng = eng_map[st.assigned_engineer_id]
        order = order_map[st.order_id]
        orig_task = next(t for t in order.tasks if t.task_name == st.task_name)
        expected_dur = calculate_effective_duration(eng, orig_task, order.chiller_capacity_tr)
        expected_is_sec = get_skill_type(eng, st.task_name) == SkillType.SECONDARY

        assert st.duration_days == expected_dur
        assert st.is_secondary_skill is expected_is_sec
        assert st.end_day - st.start_day == st.duration_days


def test_planning_horizon_positive() -> None:
    """Verify horizon calculation covers worst-case durations."""
    dataset = load_data(SAMPLE_DATA_PATH)
    horizon_hd = compute_planning_horizon_half_days(dataset.orders)
    assert horizon_hd >= 90
