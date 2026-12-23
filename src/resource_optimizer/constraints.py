"""CP-SAT constraint builders for chiller design engineering scheduling."""

from __future__ import annotations

from dataclasses import dataclass

from ortools.sat.python import cp_model

from .models import CustomerOrder, Engineer, EngineeringTask
from .skill_manager import (
    SkillType,
    calculate_effective_half_days,
    get_skill_type,
    is_engineer_eligible,
)


@dataclass
class TaskAssignmentVar:
    """CP-SAT decision variables for one (task, eligible engineer) option."""

    order_id: str
    task: EngineeringTask
    engineer: Engineer
    skill_type: SkillType
    duration_half_days: int
    is_assigned: cp_model.IntVar
    start: cp_model.IntVar
    end: cp_model.IntVar
    interval: cp_model.IntervalVar


@dataclass
class TaskScheduleVars:
    """CP-SAT summary variables for a single engineering task."""

    order_id: str
    task: EngineeringTask
    start: cp_model.IntVar
    end: cp_model.IntVar
    options: list[TaskAssignmentVar]


def compute_planning_horizon_half_days(orders: list[CustomerOrder]) -> int:
    """Compute a safe finite planning horizon in half-days.

    Uses the worst-case sequential sum of all tasks assuming secondary-skill
    durations (1.25x rounded up to nearest 0.5 day), ensuring all feasible
    schedules and unavoidable delays fit within the horizon.
    """
    total_half_days = 0
    for order in orders:
        for task in order.tasks:
            total_half_days += calculate_effective_half_days(
                task.duration_days, SkillType.SECONDARY
            )
    return max(total_half_days, 2)


def build_task_variables(
    model: cp_model.CpModel,
    orders: list[CustomerOrder],
    engineers: list[Engineer],
    horizon_half_days: int,
) -> tuple[dict[tuple[str, str], TaskScheduleVars], dict[str, list[cp_model.IntervalVar]]]:
    """Create CP-SAT task variables, optional engineer intervals, and assignment constraints.

    Enforces:
    - Skill eligibility (including Rohan's <= 200 TR Thermal Sizing restriction).
    - Effective duration in integer half-days (1.0x primary, 1.25x ceil-0.5 secondary).
    - Every task is assigned to exactly one eligible engineer.
    """
    task_vars: dict[tuple[str, str], TaskScheduleVars] = {}
    engineer_intervals: dict[str, list[cp_model.IntervalVar]] = {
        eng.engineer_id: [] for eng in engineers
    }

    for order in orders:
        for task in order.tasks:
            key = (order.order_id, task.task_name)
            t_start = model.new_int_var(
                0, horizon_half_days, f"start_{order.order_id}_{task.sequence_order}"
            )
            t_end = model.new_int_var(
                0, horizon_half_days, f"end_{order.order_id}_{task.sequence_order}"
            )

            options: list[TaskAssignmentVar] = []
            for eng in engineers:
                if not is_engineer_eligible(eng, task.task_name, order.chiller_capacity_tr):
                    continue

                skill_type = get_skill_type(eng, task.task_name)
                assert skill_type is not None
                dur_hd = calculate_effective_half_days(task.duration_days, skill_type)

                suffix = f"{order.order_id}_{task.sequence_order}_{eng.engineer_id}"
                is_assigned = model.new_bool_var(f"assign_{suffix}")
                opt_start = model.new_int_var(0, horizon_half_days, f"ostart_{suffix}")
                opt_end = model.new_int_var(0, horizon_half_days, f"oend_{suffix}")
                interval = model.new_optional_interval_var(
                    opt_start, dur_hd, opt_end, is_assigned, f"iv_{suffix}"
                )

                # Link task start/end to the chosen option
                model.add(t_start == opt_start).only_enforce_if(is_assigned)
                model.add(t_end == opt_end).only_enforce_if(is_assigned)

                engineer_intervals[eng.engineer_id].append(interval)
                options.append(
                    TaskAssignmentVar(
                        order_id=order.order_id,
                        task=task,
                        engineer=eng,
                        skill_type=skill_type,
                        duration_half_days=dur_hd,
                        is_assigned=is_assigned,
                        start=opt_start,
                        end=opt_end,
                        interval=interval,
                    )
                )

            if not options:
                raise ValueError(
                    f"No eligible engineer found for task '{task.task_name}' "
                    f"in order '{order.order_id}' ({order.chiller_capacity_tr} TR)."
                )

            # Every task must be assigned to exactly one eligible engineer
            model.add_exactly_one([opt.is_assigned for opt in options])

            task_vars[key] = TaskScheduleVars(
                order_id=order.order_id,
                task=task,
                start=t_start,
                end=t_end,
                options=options,
            )

    return task_vars, engineer_intervals


def add_precedence_constraints(
    model: cp_model.CpModel,
    orders: list[CustomerOrder],
    task_vars: dict[tuple[str, str], TaskScheduleVars],
) -> None:
    """Enforce sequential task precedence within each customer order."""
    for order in orders:
        ordered_tasks = sorted(order.tasks, key=lambda t: t.sequence_order)
        for prev_task, next_task in zip(ordered_tasks, ordered_tasks[1:]):
            prev_var = task_vars[(order.order_id, prev_task.task_name)]
            next_var = task_vars[(order.order_id, next_task.task_name)]
            model.add(next_var.start >= prev_var.end)


def add_engineer_no_overlap_constraints(
    model: cp_model.CpModel,
    engineer_intervals: dict[str, list[cp_model.IntervalVar]],
) -> None:
    """Ensure each engineer works on at most one task at any time."""
    for intervals in engineer_intervals.values():
        if intervals:
            model.add_no_overlap(intervals)
