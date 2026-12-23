"""CP-SAT baseline scheduler for Phase 2 (Scenario 1)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ortools.sat.python import cp_model

from .constraints import (
    add_engineer_no_overlap_constraints,
    add_precedence_constraints,
    build_task_variables,
    compute_planning_horizon_half_days,
)
from .models import CustomerOrder, ResourceDataset
from .objective import add_weighted_tardiness_objective
from .skill_manager import SkillType
from .validators import validate_dataset


class SchedulingError(Exception):
    """Raised when the CP-SAT solver fails or finds no feasible schedule."""


@dataclass(frozen=True)
class ScheduledTask:
    """Represents a single scheduled task assignment."""

    order_id: str
    task_name: str
    sequence_order: int
    assigned_engineer_id: str
    assigned_engineer_name: str
    start_half_days: int
    end_half_days: int
    duration_half_days: int
    start_day: float
    end_day: float
    duration_days: float
    is_secondary_skill: bool


@dataclass(frozen=True)
class OrderCompletionSummary:
    """Completion and tardiness metrics for one customer order."""

    order_id: str
    chiller_capacity_tr: float
    priority: str
    weight: int
    due_day: int
    completion_day: float
    tardiness_days: float
    weighted_tardiness: float


@dataclass
class ScheduleResult:
    """Complete output of the CP-SAT scheduling solver."""

    solver_status: str
    is_optimal: bool
    objective_value: float
    best_objective_bound: float
    optimality_gap_percent: Optional[float]
    solver_execution_time_sec: float
    planning_start_day: int
    makespan_days: float
    scheduled_tasks: list[ScheduledTask]
    order_summaries: list[OrderCompletionSummary]


def solve_schedule(
    dataset: ResourceDataset,
    max_time_seconds: float = 30.0,
) -> ScheduleResult:
    """Build and solve the Scenario 1 CP-SAT scheduling model."""
    validate_dataset(dataset)

    model = cp_model.CpModel()
    horizon_half_days = compute_planning_horizon_half_days(dataset.orders)

    task_vars, engineer_intervals = build_task_variables(
        model=model,
        orders=dataset.orders,
        engineers=dataset.engineers,
        horizon_half_days=horizon_half_days,
    )
    add_precedence_constraints(model, dataset.orders, task_vars)
    add_engineer_no_overlap_constraints(model, engineer_intervals)
    tardiness_vars = add_weighted_tardiness_objective(
        model=model,
        orders=dataset.orders,
        task_vars=task_vars,
        horizon_half_days=horizon_half_days,
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max_time_seconds
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 42
    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise SchedulingError(
            f"CP-SAT solver could not find a valid schedule (status: {solver.StatusName(status)})."
        )

    is_optimal = status == cp_model.OPTIMAL
    solver_status = "OPTIMAL" if is_optimal else "FEASIBLE"

    # Objective in CP-SAT is in weighted half-days; divide by 2.0 for weighted working days
    objective_value = solver.ObjectiveValue() / 2.0
    best_bound = solver.BestObjectiveBound() / 2.0
    if is_optimal:
        optimality_gap_percent: Optional[float] = 0.0
    elif objective_value > 0:
        optimality_gap_percent = abs(objective_value - best_bound) / objective_value * 100.0
    else:
        optimality_gap_percent = None

    scheduled_tasks: list[ScheduledTask] = []
    max_end_half_days = 0
    for order in dataset.orders:
        for task in sorted(order.tasks, key=lambda t: t.sequence_order):
            t_var = task_vars[(order.order_id, task.task_name)]
            chosen = next(
                (opt for opt in t_var.options if solver.Value(opt.is_assigned) == 1),
                None,
            )
            if chosen is None:
                raise SchedulingError(
                    f"Solver returned no assignment for {order.order_id} - {task.task_name}."
                )

            start_hd = solver.Value(chosen.start)
            end_hd = solver.Value(chosen.end)
            dur_hd = chosen.duration_half_days
            max_end_half_days = max(max_end_half_days, end_hd)

            scheduled_tasks.append(
                ScheduledTask(
                    order_id=order.order_id,
                    task_name=task.task_name,
                    sequence_order=task.sequence_order,
                    assigned_engineer_id=chosen.engineer.engineer_id,
                    assigned_engineer_name=chosen.engineer.name,
                    start_half_days=start_hd,
                    end_half_days=end_hd,
                    duration_half_days=dur_hd,
                    start_day=dataset.planning_start_day + start_hd / 2.0,
                    end_day=dataset.planning_start_day + end_hd / 2.0,
                    duration_days=dur_hd / 2.0,
                    is_secondary_skill=(chosen.skill_type == SkillType.SECONDARY),
                )
            )

    order_map: dict[str, CustomerOrder] = {o.order_id: o for o in dataset.orders}
    order_summaries: list[OrderCompletionSummary] = []
    for t_var in tardiness_vars:
        order = order_map[t_var.order_id]
        completion_hd = solver.Value(t_var.completion_half_days)
        tardiness_hd = solver.Value(t_var.tardiness_half_days)
        completion_day = completion_hd / 2.0
        tardiness_days = tardiness_hd / 2.0
        order_summaries.append(
            OrderCompletionSummary(
                order_id=order.order_id,
                chiller_capacity_tr=order.chiller_capacity_tr,
                priority=order.priority,
                weight=order.weight,
                due_day=order.due_day,
                completion_day=completion_day,
                tardiness_days=tardiness_days,
                weighted_tardiness=order.weight * tardiness_days,
            )
        )

    return ScheduleResult(
        solver_status=solver_status,
        is_optimal=is_optimal,
        objective_value=objective_value,
        best_objective_bound=best_bound,
        optimality_gap_percent=optimality_gap_percent,
        solver_execution_time_sec=solver.WallTime(),
        planning_start_day=dataset.planning_start_day,
        makespan_days=max_end_half_days / 2.0,
        scheduled_tasks=scheduled_tasks,
        order_summaries=order_summaries,
    )
