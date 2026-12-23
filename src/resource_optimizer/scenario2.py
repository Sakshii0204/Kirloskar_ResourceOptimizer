"""Phase 3 – Scenario 2: Disruption handling, CP-SAT rescheduling, comparison, and outputs."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import pandas as pd
from ortools.sat.python import cp_model

from .constraints import (
    TaskAssignmentVar,
    TaskScheduleVars,
    add_engineer_no_overlap_constraints,
    compute_planning_horizon_half_days,
)
from .data_loader import load_data
from .disruption import (
    EngineerUnavailability,
    FrozenTaskSegment,
    RemainingTaskWork,
    create_ord_105,
    get_scenario2_unavailability,
    load_baseline_schedule_csv,
    partition_work_at_cutoff,
)
from .metrics import (
    EngineerUtilization,
    calculate_engineer_utilization,
)
from .models import CustomerOrder, Engineer, ResourceDataset
from .scheduler import (
    OrderCompletionSummary,
    ScheduledTask,
    ScheduleResult,
    SchedulingError,
    solve_schedule,
)
from .skill_manager import (
    SkillType,
    calculate_effective_half_days,
    get_eligible_engineers,
    get_skill_type,
    is_engineer_eligible,
)
from .validators import validate_dataset

SCENARIO2_CSV_COLUMNS: list[str] = [
    "Order_ID",
    "Task_Name",
    "Assigned_Engineer",
    "Start_Day",
    "End_Day",
    "Duration_Days",
    "Is_Secondary_Skill",
    "Is_Frozen",
]

COMPARISON_CSV_COLUMNS: list[str] = [
    "Order_ID",
    "Priority",
    "Due_Day",
    "Scenario1_Completion_Day",
    "Scenario2_Completion_Day",
    "Scenario1_Tardiness",
    "Scenario2_Tardiness",
    "Scenario1_Weighted_Tardiness",
    "Scenario2_Weighted_Tardiness",
    "Change_In_Completion_Day",
    "Slipped_Vs_Scenario1",
]


@dataclass(frozen=True)
class Scenario2TaskRecord:
    """Represents a frozen or rescheduled task segment in Scenario 2."""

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
    is_frozen: bool


@dataclass
class Scenario2Result:
    """Complete output of Scenario 2 disruption rescheduling."""

    baseline_result: ScheduleResult
    rescheduled_result: ScheduleResult
    task_records: list[Scenario2TaskRecord]
    all_orders: list[CustomerOrder]
    engineers: list[Engineer]
    unavailabilities: list[EngineerUnavailability]
    utilizations: list[EngineerUtilization]
    comparison_rows: list[dict[str, Any]]
    bottleneck_analysis: dict[str, Any]
    mitigation_recommendations: dict[str, Any]


def solve_scenario2(
    baseline_dataset: ResourceDataset,
    baseline_result: Optional[ScheduleResult] = None,
    reschedule_start_day: int = 3,
    max_time_seconds: float = 30.0,
) -> Scenario2Result:
    """Build and solve the Scenario 2 CP-SAT rescheduling model."""
    validate_dataset(baseline_dataset)
    if baseline_result is None:
        baseline_result = solve_schedule(baseline_dataset, max_time_seconds=max_time_seconds)

    ord_105 = create_ord_105()
    all_orders = list(baseline_dataset.orders) + [ord_105]
    combined_dataset = ResourceDataset(
        planning_start_day=baseline_dataset.planning_start_day,
        orders=all_orders,
        engineers=baseline_dataset.engineers,
        required_task_sequence=baseline_dataset.required_task_sequence,
    )
    validate_dataset(combined_dataset)

    unavailabilities = get_scenario2_unavailability()
    frozen_segments, remaining_work = partition_work_at_cutoff(
        baseline_result=baseline_result,
        baseline_orders=baseline_dataset.orders,
        new_orders=[ord_105],
        reschedule_start_day=reschedule_start_day,
    )

    model = cp_model.CpModel()
    # Add unavailability buffer to worst-case horizon
    horizon_half_days = compute_planning_horizon_half_days(all_orders) + sum(
        u.duration_half_days for u in unavailabilities
    )

    eng_map: dict[str, Engineer] = {e.engineer_id: e for e in baseline_dataset.engineers}
    engineer_intervals: dict[str, list[cp_model.IntervalVar]] = {
        e.engineer_id: [] for e in baseline_dataset.engineers
    }

    # 1. Add fixed intervals for frozen completed segments
    frozen_end_by_key: dict[tuple[str, str], int] = {}
    for seg in frozen_segments:
        iv = model.new_fixed_size_interval_var(
            seg.start_half_days,
            seg.duration_half_days,
            f"frozen_{seg.order_id}_{seg.sequence_order}",
        )
        engineer_intervals[seg.assigned_engineer_id].append(iv)
        frozen_end_by_key[(seg.order_id, seg.task_name)] = seg.end_half_days

    # 2. Add fixed unavailability intervals (e.g., Anil E1 Days 3-5)
    for idx, unavail in enumerate(unavailabilities):
        iv = model.new_fixed_size_interval_var(
            unavail.start_half_days,
            unavail.duration_half_days,
            f"unavail_{unavail.engineer_id}_{idx}",
        )
        engineer_intervals[unavail.engineer_id].append(iv)

    # 3. Build CP-SAT decision variables for remaining & new work
    remaining_vars: dict[tuple[str, str], TaskScheduleVars] = {}
    for work in remaining_work:
        key = (work.order_id, work.task.task_name)
        t_start = model.new_int_var(
            work.release_half_days,
            horizon_half_days,
            f"s2_start_{work.order_id}_{work.task.sequence_order}",
        )
        t_end = model.new_int_var(
            work.release_half_days,
            horizon_half_days,
            f"s2_end_{work.order_id}_{work.task.sequence_order}",
        )

        candidate_engineers = (
            [eng_map[work.pinned_engineer_id]]
            if work.pinned_engineer_id is not None
            else baseline_dataset.engineers
        )

        options: list[TaskAssignmentVar] = []
        for eng in candidate_engineers:
            if not is_engineer_eligible(eng, work.task.task_name, work.chiller_capacity_tr):
                continue

            skill_type = get_skill_type(eng, work.task.task_name)
            assert skill_type is not None
            dur_hd = (
                work.remaining_half_days_override
                if work.remaining_half_days_override is not None
                else calculate_effective_half_days(work.task.duration_days, skill_type)
            )

            suffix = f"s2_{work.order_id}_{work.task.sequence_order}_{eng.engineer_id}"
            is_assigned = model.new_bool_var(f"assign_{suffix}")
            opt_start = model.new_int_var(
                work.release_half_days, horizon_half_days, f"ostart_{suffix}"
            )
            opt_end = model.new_int_var(
                work.release_half_days, horizon_half_days, f"oend_{suffix}"
            )
            interval = model.new_optional_interval_var(
                opt_start, dur_hd, opt_end, is_assigned, f"iv_{suffix}"
            )

            model.add(t_start == opt_start).only_enforce_if(is_assigned)
            model.add(t_end == opt_end).only_enforce_if(is_assigned)

            engineer_intervals[eng.engineer_id].append(interval)
            options.append(
                TaskAssignmentVar(
                    order_id=work.order_id,
                    task=work.task,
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
            raise SchedulingError(
                f"No eligible engineer for remaining task '{work.task.task_name}' "
                f"in order '{work.order_id}'."
            )

        model.add_exactly_one([opt.is_assigned for opt in options])
        remaining_vars[key] = TaskScheduleVars(
            order_id=work.order_id,
            task=work.task,
            start=t_start,
            end=t_end,
            options=options,
        )

    # 4. Enforce sequential precedence within every order
    for order in all_orders:
        ordered_tasks = sorted(order.tasks, key=lambda t: t.sequence_order)
        for prev_task, next_task in zip(ordered_tasks, ordered_tasks[1:]):
            prev_key = (order.order_id, prev_task.task_name)
            next_key = (order.order_id, next_task.task_name)
            if next_key not in remaining_vars:
                continue
            next_var = remaining_vars[next_key]
            if prev_key in remaining_vars:
                model.add(next_var.start >= remaining_vars[prev_key].end)
            else:
                model.add(next_var.start >= frozen_end_by_key[prev_key])

    # 5. Enforce engineer no-overlap (covers frozen, unavailable, and rescheduled intervals)
    add_engineer_no_overlap_constraints(model, engineer_intervals)

    # 6. Minimize total weighted tardiness across all 5 orders
    weighted_terms: list[cp_model.LinearExpr] = []
    order_tardiness_exprs: list[tuple[CustomerOrder, Any, cp_model.IntVar]] = []
    for order in all_orders:
        final_task = max(order.tasks, key=lambda t: t.sequence_order)
        final_key = (order.order_id, final_task.task_name)
        due_hd = order.due_day * 2
        tardiness_hd = model.new_int_var(0, horizon_half_days, f"s2_tard_{order.order_id}")

        if final_key in remaining_vars:
            comp_expr: Any = remaining_vars[final_key].end
        else:
            comp_expr = frozen_end_by_key[final_key]

        model.add(tardiness_hd >= comp_expr - due_hd)
        order_tardiness_exprs.append((order, comp_expr, tardiness_hd))
        weighted_terms.append(order.weight * tardiness_hd)

    model.minimize(sum(weighted_terms))

    # 7. Solve deterministically (single worker + fixed seed)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max_time_seconds
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 42
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise SchedulingError(
            f"Scenario 2 CP-SAT solver failed with status: {solver.StatusName(status)}."
        )

    is_optimal = status == cp_model.OPTIMAL
    solver_status = "OPTIMAL" if is_optimal else "FEASIBLE"
    objective_value = solver.ObjectiveValue() / 2.0
    best_bound = solver.BestObjectiveBound() / 2.0
    optimality_gap = (
        0.0
        if is_optimal
        else (abs(objective_value - best_bound) / objective_value * 100.0 if objective_value > 0 else None)
    )

    # 8. Collect all frozen + rescheduled task records
    task_records: list[Scenario2TaskRecord] = []
    scheduled_tasks_for_metrics: list[ScheduledTask] = []
    max_end_hd = 0

    for seg in frozen_segments:
        max_end_hd = max(max_end_hd, seg.end_half_days)
        rec = Scenario2TaskRecord(
            order_id=seg.order_id,
            task_name=seg.task_name,
            sequence_order=seg.sequence_order,
            assigned_engineer_id=seg.assigned_engineer_id,
            assigned_engineer_name=seg.assigned_engineer_name,
            start_half_days=seg.start_half_days,
            end_half_days=seg.end_half_days,
            duration_half_days=seg.duration_half_days,
            start_day=baseline_dataset.planning_start_day + seg.start_half_days / 2.0,
            end_day=baseline_dataset.planning_start_day + seg.end_half_days / 2.0,
            duration_days=seg.duration_half_days / 2.0,
            is_secondary_skill=seg.is_secondary_skill,
            is_frozen=True,
        )
        task_records.append(rec)
        scheduled_tasks_for_metrics.append(
            ScheduledTask(
                order_id=rec.order_id,
                task_name=rec.task_name,
                sequence_order=rec.sequence_order,
                assigned_engineer_id=rec.assigned_engineer_id,
                assigned_engineer_name=rec.assigned_engineer_name,
                start_half_days=rec.start_half_days,
                end_half_days=rec.end_half_days,
                duration_half_days=rec.duration_half_days,
                start_day=rec.start_day,
                end_day=rec.end_day,
                duration_days=rec.duration_days,
                is_secondary_skill=rec.is_secondary_skill,
            )
        )

    for work in remaining_work:
        t_var = remaining_vars[(work.order_id, work.task.task_name)]
        chosen = next(opt for opt in t_var.options if solver.Value(opt.is_assigned) == 1)
        start_hd = solver.Value(chosen.start)
        end_hd = solver.Value(chosen.end)
        dur_hd = chosen.duration_half_days
        max_end_hd = max(max_end_hd, end_hd)

        rec = Scenario2TaskRecord(
            order_id=work.order_id,
            task_name=work.task.task_name,
            sequence_order=work.task.sequence_order,
            assigned_engineer_id=chosen.engineer.engineer_id,
            assigned_engineer_name=chosen.engineer.name,
            start_half_days=start_hd,
            end_half_days=end_hd,
            duration_half_days=dur_hd,
            start_day=baseline_dataset.planning_start_day + start_hd / 2.0,
            end_day=baseline_dataset.planning_start_day + end_hd / 2.0,
            duration_days=dur_hd / 2.0,
            is_secondary_skill=(chosen.skill_type == SkillType.SECONDARY),
            is_frozen=False,
        )
        task_records.append(rec)
        scheduled_tasks_for_metrics.append(
            ScheduledTask(
                order_id=rec.order_id,
                task_name=rec.task_name,
                sequence_order=rec.sequence_order,
                assigned_engineer_id=rec.assigned_engineer_id,
                assigned_engineer_name=rec.assigned_engineer_name,
                start_half_days=rec.start_half_days,
                end_half_days=rec.end_half_days,
                duration_half_days=rec.duration_half_days,
                start_day=rec.start_day,
                end_day=rec.end_day,
                duration_days=rec.duration_days,
                is_secondary_skill=rec.is_secondary_skill,
            )
        )

    task_records.sort(key=lambda r: (r.order_id, r.sequence_order, r.start_half_days))
    scheduled_tasks_for_metrics.sort(key=lambda r: (r.order_id, r.sequence_order, r.start_half_days))

    order_summaries: list[OrderCompletionSummary] = []
    for order, comp_expr, tard_var in order_tardiness_exprs:
        comp_hd = comp_expr if isinstance(comp_expr, int) else solver.Value(comp_expr)
        tard_hd = solver.Value(tard_var)
        comp_day = comp_hd / 2.0
        tard_days = tard_hd / 2.0
        order_summaries.append(
            OrderCompletionSummary(
                order_id=order.order_id,
                chiller_capacity_tr=order.chiller_capacity_tr,
                priority=order.priority,
                weight=order.weight,
                due_day=order.due_day,
                completion_day=comp_day,
                tardiness_days=tard_days,
                weighted_tardiness=order.weight * tard_days,
            )
        )

    rescheduled_result = ScheduleResult(
        solver_status=solver_status,
        is_optimal=is_optimal,
        objective_value=objective_value,
        best_objective_bound=best_bound,
        optimality_gap_percent=optimality_gap,
        solver_execution_time_sec=solver.WallTime(),
        planning_start_day=baseline_dataset.planning_start_day,
        makespan_days=max_end_hd / 2.0,
        scheduled_tasks=scheduled_tasks_for_metrics,
        order_summaries=order_summaries,
    )

    utilizations = calculate_engineer_utilization(rescheduled_result, baseline_dataset.engineers)
    comparison_rows = build_scenario_comparison(baseline_result, rescheduled_result)
    bottleneck_analysis = analyze_scenario2_bottlenecks(
        task_records, all_orders, baseline_dataset.engineers, utilizations
    )
    mitigation_recommendations = build_mitigation_recommendations(
        bottleneck_analysis, utilizations, order_summaries
    )

    return Scenario2Result(
        baseline_result=baseline_result,
        rescheduled_result=rescheduled_result,
        task_records=task_records,
        all_orders=all_orders,
        engineers=baseline_dataset.engineers,
        unavailabilities=unavailabilities,
        utilizations=utilizations,
        comparison_rows=comparison_rows,
        bottleneck_analysis=bottleneck_analysis,
        mitigation_recommendations=mitigation_recommendations,
    )


def build_scenario_comparison(
    baseline_result: ScheduleResult,
    scenario2_result: ScheduleResult,
) -> list[dict[str, Any]]:
    """Build order-level comparison between Scenario 1 and Scenario 2."""
    s1_by_id = {s.order_id: s for s in baseline_result.order_summaries}
    rows: list[dict[str, Any]] = []

    for s2 in scenario2_result.order_summaries:
        s1 = s1_by_id.get(s2.order_id)
        if s1 is None:
            rows.append(
                {
                    "Order_ID": s2.order_id,
                    "Priority": s2.priority,
                    "Due_Day": s2.due_day,
                    "Scenario1_Completion_Day": "N/A",
                    "Scenario2_Completion_Day": s2.completion_day,
                    "Scenario1_Tardiness": "N/A",
                    "Scenario2_Tardiness": s2.tardiness_days,
                    "Scenario1_Weighted_Tardiness": "N/A",
                    "Scenario2_Weighted_Tardiness": s2.weighted_tardiness,
                    "Change_In_Completion_Day": "N/A",
                    "Slipped_Vs_Scenario1": "N/A (New Order)",
                }
            )
        else:
            delta = round(s2.completion_day - s1.completion_day, 2)
            slipped = s2.completion_day > s1.completion_day
            rows.append(
                {
                    "Order_ID": s2.order_id,
                    "Priority": s2.priority,
                    "Due_Day": s2.due_day,
                    "Scenario1_Completion_Day": s1.completion_day,
                    "Scenario2_Completion_Day": s2.completion_day,
                    "Scenario1_Tardiness": s1.tardiness_days,
                    "Scenario2_Tardiness": s2.tardiness_days,
                    "Scenario1_Weighted_Tardiness": s1.weighted_tardiness,
                    "Scenario2_Weighted_Tardiness": s2.weighted_tardiness,
                    "Change_In_Completion_Day": delta,
                    "Slipped_Vs_Scenario1": slipped,
                }
            )
    return rows


def analyze_scenario2_bottlenecks(
    task_records: list[Scenario2TaskRecord],
    all_orders: list[CustomerOrder],
    engineers: list[Engineer],
    utilizations: list[EngineerUtilization],
) -> dict[str, Any]:
    """Distinguish highest utilization, single-point-of-failure risk, and skill coverage shortage."""
    highest_util = max(utilizations, key=lambda u: u.utilization_percent)

    sole_tasks_by_eng: dict[str, list[str]] = {e.engineer_id: [] for e in engineers}
    for order in all_orders:
        for task in order.tasks:
            eligible = get_eligible_engineers(
                engineers, task.task_name, order.chiller_capacity_tr
            )
            if len(eligible) == 1:
                sole_tasks_by_eng[eligible[0].engineer_id].append(
                    f"{order.order_id} {task.task_name}"
                )

    spof_engineers = [
        {
            "engineer_id": e.engineer_id,
            "engineer_name": e.name,
            "role": e.role,
            "sole_task_count": len(sole_tasks_by_eng[e.engineer_id]),
            "sole_tasks": sole_tasks_by_eng[e.engineer_id],
        }
        for e in engineers
        if sole_tasks_by_eng[e.engineer_id]
    ]

    return {
        "highest_utilization_engineer": {
            "engineer_id": highest_util.engineer_id,
            "engineer_name": highest_util.engineer_name,
            "utilization_percent": highest_util.utilization_percent,
            "assigned_days": highest_util.total_assigned_days,
            "available_days": highest_util.available_days,
        },
        "single_point_of_failure_risks": spof_engineers,
        "skill_coverage_shortages": [
            "Electrical & PLC: only E5 (Vikram) qualified across all 5 orders (0 backup).",
            "Thermal Sizing > 200 TR: only E1 (Anil) qualified (ORD-103 500 TR blocked during Anil's Days 3-5 absence).",
        ],
    }


def build_mitigation_recommendations(
    bottleneck_analysis: dict[str, Any],
    utilizations: list[EngineerUtilization],
    order_summaries: list[OrderCompletionSummary],
) -> dict[str, Any]:
    """Build structured mitigation recommendations separating facts from unsimulated proposals."""
    delayed_orders = [s.order_id for s in order_summaries if s.tardiness_days > 0]
    return {
        "findings_from_optimization": [
            f"Highest utilization: {bottleneck_analysis['highest_utilization_engineer']['engineer_id']} "
            f"({bottleneck_analysis['highest_utilization_engineer']['engineer_name']}) at "
            f"{bottleneck_analysis['highest_utilization_engineer']['utilization_percent']:.2f}%.",
            "Single-point-of-failure risks: E5 (Vikram) for all 5 Electrical & PLC tasks; "
            "E1 (Anil) for >200 TR Thermal Sizing (ORD-103 paused Days 3-5).",
            f"Delayed orders in Scenario 2: {', '.join(delayed_orders) if delayed_orders else 'None'}.",
        ],
        "engineering_recommendations": {
            "subcontracting": (
                "Non-proprietary 2D Manufacturing Drawings or standard CAD detailing for lower-priority "
                "orders (e.g., ORD-104) could be considered for vetted external vendors without "
                "compromising core >200 TR thermal IP."
            ),
            "cross_training": (
                "Cross-train a CAD engineer (E2 Priya or E3 Rohan) on Electrical & PLC to eliminate "
                "E5's zero-backup single-point-of-failure, and upskill E3 (Rohan) for >200 TR "
                "Thermal Sizing review under E1 supervision."
            ),
            "selective_overtime": (
                "Targeted overtime on post-Day-5 E1/E5 critical-path tasks (e.g., ORD-103 Thermal Sizing "
                "and Electrical & PLC) could compress recovery if labor rules and fatigue limits permit."
            ),
        },
        "requires_separate_simulation": (
            "Quantitative tardiness reductions from subcontracting, cross-training, or overtime "
            "are not claimed here; each option requires a dedicated CP-SAT re-optimization run."
        ),
    }


def export_scenario2_outputs(
    result: Scenario2Result,
    schedule_csv_path: str | Path = "outputs/scenario2_schedule.csv",
    comparison_csv_path: str | Path = "outputs/scenario_comparison.csv",
    metrics_json_path: str | Path = "outputs/scenario2_metrics.json",
    gantt_png_path: str | Path = "outputs/scenario2_gantt.png",
) -> dict[str, Path]:
    """Export all required Scenario 2 CSV, JSON, and Gantt PNG artifacts."""
    sched_path = Path(schedule_csv_path)
    sched_path.parent.mkdir(parents=True, exist_ok=True)
    sched_rows = [
        {
            "Order_ID": r.order_id,
            "Task_Name": r.task_name,
            "Assigned_Engineer": f"{r.assigned_engineer_id} ({r.assigned_engineer_name})",
            "Start_Day": r.start_day,
            "End_Day": r.end_day,
            "Duration_Days": r.duration_days,
            "Is_Secondary_Skill": r.is_secondary_skill,
            "Is_Frozen": r.is_frozen,
        }
        for r in result.task_records
    ]
    pd.DataFrame(sched_rows, columns=SCENARIO2_CSV_COLUMNS).to_csv(sched_path, index=False)

    comp_path = Path(comparison_csv_path)
    s1_4_total = round(sum(s.weighted_tardiness for s in result.baseline_result.order_summaries), 2)
    s2_4_total = round(
        sum(
            s.weighted_tardiness
            for s in result.rescheduled_result.order_summaries
            if s.order_id != "ORD-105"
        ),
        2,
    )
    s2_5_total = round(result.rescheduled_result.objective_value, 2)
    comp_with_totals = list(result.comparison_rows) + [
        {
            "Order_ID": "TOTAL (Original 4 Orders)",
            "Priority": "-",
            "Due_Day": "-",
            "Scenario1_Completion_Day": "-",
            "Scenario2_Completion_Day": "-",
            "Scenario1_Tardiness": "-",
            "Scenario2_Tardiness": "-",
            "Scenario1_Weighted_Tardiness": s1_4_total,
            "Scenario2_Weighted_Tardiness": s2_4_total,
            "Change_In_Completion_Day": "-",
            "Slipped_Vs_Scenario1": "Direct 4-order comparison",
        },
        {
            "Order_ID": "TOTAL (All 5 Orders incl. ORD-105)",
            "Priority": "-",
            "Due_Day": "-",
            "Scenario1_Completion_Day": "-",
            "Scenario2_Completion_Day": "-",
            "Scenario1_Tardiness": "-",
            "Scenario2_Tardiness": "-",
            "Scenario1_Weighted_Tardiness": "N/A",
            "Scenario2_Weighted_Tardiness": s2_5_total,
            "Change_In_Completion_Day": "-",
            "Slipped_Vs_Scenario1": "Not directly comparable with Scenario 1 (includes new order ORD-105)",
        },
    ]
    pd.DataFrame(comp_with_totals, columns=COMPARISON_CSV_COLUMNS).to_csv(
        comp_path, index=False
    )

    secondary_tasks = [
        {
            "order_id": r.order_id,
            "task_name": r.task_name,
            "assigned_engineer": f"{r.assigned_engineer_id} ({r.assigned_engineer_name})",
            "duration_days": r.duration_days,
            "is_frozen": r.is_frozen,
        }
        for r in result.task_records
        if r.is_secondary_skill
    ]
    delayed_orders = [s for s in result.rescheduled_result.order_summaries if s.tardiness_days > 0]

    # Orders affected by Anil's Days 3-5 absence (ORD-103 paused; ORD-105 delayed or routed to E3)
    orders_affected_by_anil = ["ORD-103"]
    metrics_payload = {
        "solver_status": result.rescheduled_result.solver_status,
        "is_optimal": result.rescheduled_result.is_optimal,
        "total_weighted_tardiness": result.rescheduled_result.objective_value,
        "best_objective_bound": result.rescheduled_result.best_objective_bound,
        "optimality_gap_percent": result.rescheduled_result.optimality_gap_percent,
        "solver_execution_time_sec": result.rescheduled_result.solver_execution_time_sec,
        "makespan_days": result.rescheduled_result.makespan_days,
        "delayed_orders_count": len(delayed_orders),
        "orders_affected_by_anil_absence": orders_affected_by_anil,
        "comparison_totals": {
            "scenario1_original_4_orders_weighted_tardiness": s1_4_total,
            "scenario2_original_4_orders_weighted_tardiness": s2_4_total,
            "scenario2_all_5_orders_weighted_tardiness": s2_5_total,
            "note": (
                "scenario2_all_5_orders_weighted_tardiness includes new order ORD-105 and is "
                "not directly comparable with Scenario 1's 4-order total."
            ),
        },
        "order_summaries": [asdict(s) for s in result.rescheduled_result.order_summaries],
        "engineer_utilization": [asdict(u) for u in result.utilizations],
        "secondary_skill_tasks": secondary_tasks,
        "bottleneck_analysis": result.bottleneck_analysis,
        "mitigation_recommendations": result.mitigation_recommendations,
    }
    json_path = Path(metrics_json_path)
    json_path.write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")

    gantt_path = generate_scenario2_gantt(result, gantt_png_path)
    return {
        "schedule_csv": sched_path,
        "comparison_csv": comp_path,
        "metrics_json": json_path,
        "gantt_png": gantt_path,
    }


def generate_scenario2_gantt(
    result: Scenario2Result,
    output_path: str | Path,
) -> Path:
    """Generate Gantt chart for Scenario 2 showing frozen work, Anil's absence, and ORD-105."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    order_colors = {
        "ORD-101": "#2b7bba",
        "ORD-102": "#e68a00",
        "ORD-103": "#c93b2b",
        "ORD-104": "#2e9e5b",
        "ORD-105": "#7b4ea3",
    }

    records = sorted(
        result.task_records,
        key=lambda r: (r.order_id, r.sequence_order, r.start_half_days),
        reverse=True,
    )

    fig, ax = plt.subplots(figsize=(15, 11))
    y_positions = list(range(len(records)))
    y_labels = [
        f"{r.order_id} | {r.task_name}" + (" [FROZEN]" if r.is_frozen else "")
        for r in records
    ]

    # Shade Anil's unavailability window (Days 3-5: [3.0, 6.0))
    ax.axvspan(3.0, 6.0, color="#ffcccc", alpha=0.32, zorder=0)
    ax.axvline(3.0, color="#b30000", linestyle="--", linewidth=1.2, alpha=0.8)

    for idx, rec in enumerate(records):
        color = order_colors.get(rec.order_id, "#555555")
        hatch = "//" if rec.is_secondary_skill else (".." if rec.is_frozen else None)
        alpha = 0.65 if rec.is_frozen else 0.92
        ax.barh(
            idx,
            rec.duration_days,
            left=rec.start_day,
            height=0.62,
            color=color,
            edgecolor="#111111",
            linewidth=0.8,
            hatch=hatch,
            alpha=alpha,
        )
        tag = " [F]" if rec.is_frozen else (" [2nd]" if rec.is_secondary_skill else "")
        label = f"{rec.assigned_engineer_id} ({rec.assigned_engineer_name}){tag}"
        ax.text(
            rec.start_day + rec.duration_days / 2.0,
            idx,
            label,
            va="center",
            ha="center",
            color="white" if rec.duration_days >= 1.5 else "black",
            fontsize=7.8,
            fontweight="bold",
        )

    ax.set_yticks(y_positions)
    ax.set_yticklabels(y_labels, fontsize=8.2)
    ax.set_xlabel("Working Day (Reschedule Cutoff at Day 3.0)", fontsize=10, fontweight="bold")
    ax.set_title(
        f"Kirloskar Resource Optimizer – Scenario 2 Disruption Schedule "
        f"(Status: {result.rescheduled_result.solver_status}, "
        f"Total Weighted Tardiness: {result.rescheduled_result.objective_value:.1f} days)",
        fontsize=12,
        fontweight="bold",
        pad=14,
    )
    ax.set_xlim(1, max(result.rescheduled_result.makespan_days + 2.0, 20))
    ax.grid(axis="x", linestyle="--", alpha=0.45)

    legend_handles = [
        mpatches.Patch(
            color=order_colors.get(o.order_id, "#555555"),
            label=f"{o.order_id} ({int(o.chiller_capacity_tr)} TR, {o.priority}, Due Day {o.due_day})",
        )
        for o in result.all_orders
    ]
    legend_handles.extend(
        [
            mpatches.Patch(facecolor="#cccccc", edgecolor="#111111", hatch="..", label="Frozen Work (Days 1-2)"),
            mpatches.Patch(facecolor="#cccccc", edgecolor="#111111", hatch="//", label="Secondary Skill (0.8x)"),
            mpatches.Patch(color="#ffcccc", alpha=0.5, label="E1 (Anil) Unavailable (Days 3-5)"),
        ]
    )
    ax.legend(handles=legend_handles, loc="upper right", fontsize=8.2, framealpha=0.92)

    plt.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def run_scenario2(
    data_path: str | Path = "data/sample_data.json",
    baseline_csv_path: str | Path = "outputs/scenario1_schedule.csv",
) -> None:
    """Execute Scenario 2 disruption handling and print summary report."""
    dataset = load_data(data_path)
    baseline_csv = Path(baseline_csv_path)
    baseline_result = (
        load_baseline_schedule_csv(baseline_csv, dataset)
        if baseline_csv.exists()
        else None
    )
    result = solve_scenario2(dataset, baseline_result=baseline_result)
    paths = export_scenario2_outputs(result)

    s2 = result.rescheduled_result
    print("=== Kirloskar Resource Optimizer: Scenario 2 (Disruption Rescheduling) ===")
    print(f"Solver Status           : {s2.solver_status}")
    print(f"Total Weighted Tardiness: {s2.objective_value:.2f} days")
    print(f"Best Objective Bound    : {s2.best_objective_bound:.2f} days")
    print(f"Schedule Makespan       : {s2.makespan_days:.1f} working days")

    print("\n--- Scenario 1 vs Scenario 2 Comparison ---")
    for row in result.comparison_rows:
        print(
            f"{row['Order_ID']} ({row['Priority']}, Due Day {row['Due_Day']}): "
            f"S1={row['Scenario1_Completion_Day']} -> S2={row['Scenario2_Completion_Day']} "
            f"(Delta={row['Change_In_Completion_Day']}, Slipped={row['Slipped_Vs_Scenario1']}, "
            f"WT={row['Scenario2_Weighted_Tardiness']})"
        )

    print("\n--- Engineer Utilization ---")
    for util in result.utilizations:
        print(
            f"{util.engineer_id} ({util.engineer_name:<6}): "
            f"{util.total_assigned_days:>4.1f} / {util.available_days:.1f} days "
            f"({util.utilization_percent:>5.2f}%, {util.assigned_tasks_count} tasks)"
        )

    print("\n--- Saved Outputs ---")
    for name, p in paths.items():
        print(f"{name}: {p}")


if __name__ == "__main__":
    run_scenario2()
