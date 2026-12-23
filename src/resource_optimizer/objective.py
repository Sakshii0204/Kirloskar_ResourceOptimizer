"""CP-SAT objective builder for minimizing total weighted tardiness."""

from __future__ import annotations

from dataclasses import dataclass

from ortools.sat.python import cp_model

from .constraints import TaskScheduleVars
from .models import CustomerOrder


@dataclass
class OrderTardinessVar:
    """Holds CP-SAT variables for an order's completion and tardiness in half-days."""

    order_id: str
    priority_weight: int
    due_half_days: int
    completion_half_days: cp_model.IntVar
    tardiness_half_days: cp_model.IntVar


def add_weighted_tardiness_objective(
    model: cp_model.CpModel,
    orders: list[CustomerOrder],
    task_vars: dict[tuple[str, str], TaskScheduleVars],
    horizon_half_days: int,
) -> list[OrderTardinessVar]:
    """Add integer CP-SAT objective minimizing total weighted tardiness.

    Total Weighted Tardiness (half-day units) =
        SUM(priority_weight * max(0, completion_half_days - due_half_days))
    where completion_half_days is the end time of the final 2D Manufacturing Drawings task.
    """
    tardiness_vars: list[OrderTardinessVar] = []
    weighted_terms: list[cp_model.LinearExpr] = []

    for order in orders:
        final_task = max(order.tasks, key=lambda t: t.sequence_order)
        final_var = task_vars[(order.order_id, final_task.task_name)]

        due_half_days = order.due_day * 2
        tardiness_hd = model.new_int_var(
            0, horizon_half_days, f"tardiness_hd_{order.order_id}"
        )
        # tardiness_hd >= completion_half_days - due_half_days, and >= 0
        model.add(tardiness_hd >= final_var.end - due_half_days)

        tardiness_vars.append(
            OrderTardinessVar(
                order_id=order.order_id,
                priority_weight=order.weight,
                due_half_days=due_half_days,
                completion_half_days=final_var.end,
                tardiness_half_days=tardiness_hd,
            )
        )
        weighted_terms.append(order.weight * tardiness_hd)

    model.minimize(sum(weighted_terms))
    return tardiness_vars
