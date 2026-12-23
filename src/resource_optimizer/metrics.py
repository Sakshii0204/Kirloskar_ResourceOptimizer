"""Metrics, utilization, bottleneck analysis, CSV export, and Gantt chart generation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import pandas as pd

from .models import CustomerOrder, Engineer
from .scheduler import OrderCompletionSummary, ScheduleResult
from .skill_manager import get_eligible_engineers

CSV_COLUMNS: list[str] = [
    "Order_ID",
    "Task_Name",
    "Assigned_Engineer",
    "Start_Day",
    "End_Day",
    "Duration_Days",
    "Is_Secondary_Skill",
]


@dataclass(frozen=True)
class EngineerUtilization:
    """Utilization summary for a single engineer across the common planning horizon."""

    engineer_id: str
    engineer_name: str
    role: str
    assigned_tasks_count: int
    total_assigned_days: float
    available_days: float
    utilization_percent: float


@dataclass(frozen=True)
class BottleneckInfo:
    """Multi-factor bottleneck identification result."""

    engineer_id: str
    engineer_name: str
    utilization_percent: float
    assigned_tasks_count: int
    sole_qualified_tasks_count: int
    explanation: str


def calculate_order_weighted_tardiness(
    order_summaries: list[OrderCompletionSummary],
) -> float:
    """Compute total weighted tardiness from order completion summaries."""
    return sum(
        summary.weight * max(0.0, summary.completion_day - summary.due_day)
        for summary in order_summaries
    )


def calculate_engineer_utilization(
    schedule_result: ScheduleResult,
    engineers: list[Engineer],
) -> list[EngineerUtilization]:
    """Calculate utilization for each engineer over the common planning horizon."""
    available_days = schedule_result.makespan_days
    assigned_days_by_eng: dict[str, float] = {e.engineer_id: 0.0 for e in engineers}
    assigned_count_by_eng: dict[str, int] = {e.engineer_id: 0 for e in engineers}

    for task in schedule_result.scheduled_tasks:
        assigned_days_by_eng[task.assigned_engineer_id] += task.duration_days
        assigned_count_by_eng[task.assigned_engineer_id] += 1

    utilizations: list[EngineerUtilization] = []
    for eng in engineers:
        assigned = assigned_days_by_eng[eng.engineer_id]
        util_pct = (assigned / available_days * 100.0) if available_days > 0 else 0.0
        utilizations.append(
            EngineerUtilization(
                engineer_id=eng.engineer_id,
                engineer_name=eng.name,
                role=eng.role,
                assigned_tasks_count=assigned_count_by_eng[eng.engineer_id],
                total_assigned_days=assigned,
                available_days=available_days,
                utilization_percent=round(util_pct, 2),
            )
        )
    return utilizations


def identify_bottleneck(
    schedule_result: ScheduleResult,
    orders: list[CustomerOrder],
    engineers: list[Engineer],
    utilizations: list[EngineerUtilization],
) -> BottleneckInfo:
    """Identify the primary resource bottleneck using utilization, task dependency, and skill coverage."""
    sole_qualified_counts: dict[str, int] = {e.engineer_id: 0 for e in engineers}
    sole_qualified_details: dict[str, list[str]] = {e.engineer_id: [] for e in engineers}
    total_eligible_tasks: dict[str, int] = {e.engineer_id: 0 for e in engineers}

    for order in orders:
        for task in order.tasks:
            eligible = get_eligible_engineers(
                engineers, task.task_name, order.chiller_capacity_tr
            )
            for eng in eligible:
                total_eligible_tasks[eng.engineer_id] += 1
            if len(eligible) == 1:
                sole_eng = eligible[0]
                sole_qualified_counts[sole_eng.engineer_id] += 1
                sole_qualified_details[sole_eng.engineer_id].append(
                    f"{order.order_id} {task.task_name}"
                )

    util_by_id = {u.engineer_id: u for u in utilizations}

    # Multi-factor bottleneck score combining utilization, sole-dependency count, and assigned load
    def bottleneck_score(eng: Engineer) -> tuple[float, int, int]:
        u = util_by_id[eng.engineer_id]
        sole_count = sole_qualified_counts[eng.engineer_id]
        # Weight utilization plus structural sole-dependency criticality
        composite = u.utilization_percent + (sole_count * 12.0) + (u.assigned_tasks_count * 3.0)
        return (composite, sole_count, u.assigned_tasks_count)

    bottleneck_eng = max(engineers, key=bottleneck_score)
    u = util_by_id[bottleneck_eng.engineer_id]
    sole_count = sole_qualified_counts[bottleneck_eng.engineer_id]
    sole_list = sole_qualified_details[bottleneck_eng.engineer_id]

    explanation_parts = [
        f"{bottleneck_eng.engineer_id} ({bottleneck_eng.name}, {bottleneck_eng.role}) "
        f"has {u.utilization_percent:.2f}% utilization "
        f"({u.total_assigned_days:.1f} / {u.available_days:.1f} days across "
        f"{u.assigned_tasks_count} assigned tasks).",
    ]
    if sole_count > 0:
        explanation_parts.append(
            f"Sole qualified engineer for {sole_count} task(s): {', '.join(sole_list)}."
        )
    else:
        explanation_parts.append(
            f"Eligible for {total_eligible_tasks[bottleneck_eng.engineer_id]} of 20 total tasks "
            f"with limited backup capacity across concurrent orders."
        )

    return BottleneckInfo(
        engineer_id=bottleneck_eng.engineer_id,
        engineer_name=bottleneck_eng.name,
        utilization_percent=u.utilization_percent,
        assigned_tasks_count=u.assigned_tasks_count,
        sole_qualified_tasks_count=sole_count,
        explanation=" ".join(explanation_parts),
    )


def export_schedule_csv(
    schedule_result: ScheduleResult,
    output_path: str | Path,
) -> Path:
    """Export the scheduled tasks to CSV using the exact required column order."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    rows = [
        {
            "Order_ID": task.order_id,
            "Task_Name": task.task_name,
            "Assigned_Engineer": f"{task.assigned_engineer_id} ({task.assigned_engineer_name})",
            "Start_Day": task.start_day,
            "End_Day": task.end_day,
            "Duration_Days": task.duration_days,
            "Is_Secondary_Skill": task.is_secondary_skill,
        }
        for task in schedule_result.scheduled_tasks
    ]
    df = pd.DataFrame(rows, columns=CSV_COLUMNS)
    df.to_csv(path, index=False)
    return path


def generate_gantt_chart(
    schedule_result: ScheduleResult,
    orders: list[CustomerOrder],
    output_path: str | Path,
) -> Path:
    """Generate a readable Gantt chart showing orders, stages, engineers, and dependencies."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    order_colors = {
        "ORD-101": "#2b7bba",
        "ORD-102": "#e68a00",
        "ORD-103": "#c93b2b",
        "ORD-104": "#2e9e5b",
    }
    fallback_colors = ["#6b5b95", "#d64161", "#ff7b25", "#008080"]

    order_lookup = {o.order_id: o for o in orders}
    # Sort top-to-bottom by order_id then sequence_order (reverse for matplotlib y-axis)
    tasks_ordered = sorted(
        schedule_result.scheduled_tasks,
        key=lambda t: (t.order_id, t.sequence_order),
        reverse=True,
    )

    fig, ax = plt.subplots(figsize=(14, 9))

    y_positions = list(range(len(tasks_ordered)))
    y_labels = [f"{t.order_id} | {t.task_name}" for t in tasks_ordered]
    pos_by_key = {(t.order_id, t.task_name): idx for idx, t in enumerate(tasks_ordered)}

    for idx, task in enumerate(tasks_ordered):
        color = order_colors.get(
            task.order_id,
            fallback_colors[hash(task.order_id) % len(fallback_colors)],
        )
        hatch = "//" if task.is_secondary_skill else None
        ax.barh(
            idx,
            task.duration_days,
            left=task.start_day,
            height=0.62,
            color=color,
            edgecolor="#222222",
            linewidth=0.8,
            hatch=hatch,
            alpha=0.9,
        )
        skill_tag = " [2nd]" if task.is_secondary_skill else ""
        label = f"{task.assigned_engineer_id} ({task.assigned_engineer_name}){skill_tag}"
        ax.text(
            task.start_day + task.duration_days / 2.0,
            idx,
            label,
            va="center",
            ha="center",
            color="white" if task.duration_days >= 1.5 else "black",
            fontsize=8,
            fontweight="bold",
        )

    # Draw sequential dependency connectors within each order
    for order in orders:
        ordered_tasks = sorted(order.tasks, key=lambda t: t.sequence_order)
        scheduled_by_name = {
            t.task_name: t
            for t in schedule_result.scheduled_tasks
            if t.order_id == order.order_id
        }
        for prev_t, next_t in zip(ordered_tasks, ordered_tasks[1:]):
            s_prev = scheduled_by_name[prev_t.task_name]
            s_next = scheduled_by_name[next_t.task_name]
            y1 = pos_by_key[(order.order_id, prev_t.task_name)]
            y2 = pos_by_key[(order.order_id, next_t.task_name)]
            ax.annotate(
                "",
                xy=(s_next.start_day, y2),
                xytext=(s_prev.end_day, y1),
                arrowprops=dict(arrowstyle="->", color="#444444", lw=0.9, alpha=0.7),
            )

    ax.set_yticks(y_positions)
    ax.set_yticklabels(y_labels, fontsize=8.5)
    ax.set_xlabel("Working Day (Planning Starts Day 1)", fontsize=10, fontweight="bold")
    ax.set_title(
        f"Kirloskar Resource Optimizer – Scenario 1 Baseline Schedule "
        f"(Status: {schedule_result.solver_status}, "
        f"Total Weighted Tardiness: {schedule_result.objective_value:.1f} days)",
        fontsize=12,
        fontweight="bold",
        pad=14,
    )
    ax.set_xlim(1, max(schedule_result.makespan_days + 2.0, 18))
    ax.grid(axis="x", linestyle="--", alpha=0.45)

    legend_handles = [
        mpatches.Patch(
            color=order_colors.get(o.order_id, "#555555"),
            label=f"{o.order_id} ({int(o.chiller_capacity_tr)} TR, {o.priority}, Due Day {o.due_day})",
        )
        for o in orders
    ]
    legend_handles.append(
        mpatches.Patch(facecolor="#cccccc", edgecolor="#222222", hatch="//", label="Secondary Skill (0.8x)")
    )
    ax.legend(handles=legend_handles, loc="upper right", fontsize=8.5, framealpha=0.92)

    plt.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path
