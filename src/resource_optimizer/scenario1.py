"""Executable entry point for Phase 2 – Scenario 1: Baseline Optimal Scheduling."""

from __future__ import annotations

from pathlib import Path

from .data_loader import load_data
from .metrics import (
    calculate_engineer_utilization,
    export_schedule_csv,
    generate_gantt_chart,
    identify_bottleneck,
)
from .scheduler import solve_schedule


def run_scenario1(
    data_path: str | Path = "data/sample_data.json",
    csv_output_path: str | Path = "outputs/scenario1_schedule.csv",
    gantt_output_path: str | Path = "outputs/scenario1_gantt.png",
) -> None:
    """Load Phase 1 data, solve Scenario 1 with CP-SAT, export artifacts, and print report."""
    dataset = load_data(data_path)
    result = solve_schedule(dataset)
    utilizations = calculate_engineer_utilization(result, dataset.engineers)
    bottleneck = identify_bottleneck(result, dataset.orders, dataset.engineers, utilizations)

    csv_path = export_schedule_csv(result, csv_output_path)
    gantt_path = generate_gantt_chart(result, dataset.orders, gantt_output_path)

    print("=== Kirloskar Resource Optimizer: Scenario 1 (Baseline Optimal Schedule) ===")
    print(f"Solver Status         : {result.solver_status}")
    print(f"Total Weighted Tardiness: {result.objective_value:.2f} days")
    print(f"Best Objective Bound  : {result.best_objective_bound:.2f} days")
    if result.optimality_gap_percent is not None:
        print(f"Optimality Gap        : {result.optimality_gap_percent:.2f}%")
    print(f"Solver Execution Time : {result.solver_execution_time_sec:.4f} s")
    print(f"Schedule Makespan     : {result.makespan_days:.1f} working days")

    print("\n--- Order Completion & Tardiness ---")
    for summary in result.order_summaries:
        print(
            f"{summary.order_id} ({summary.priority}, weight={summary.weight}, due=Day {summary.due_day}): "
            f"Completion Day={summary.completion_day:.1f}, "
            f"Tardiness={summary.tardiness_days:.1f}d, "
            f"Weighted={summary.weighted_tardiness:.1f}"
        )

    print("\n--- Generated Schedule ---")
    for task in result.scheduled_tasks:
        skill_label = "Secondary" if task.is_secondary_skill else "Primary"
        print(
            f"{task.order_id} | {task.task_name:<25} | "
            f"{task.assigned_engineer_id} ({task.assigned_engineer_name:<6}) | "
            f"Day {task.start_day:>4.1f} -> {task.end_day:>4.1f} "
            f"({task.duration_days:.1f}d, {skill_label})"
        )

    print("\n--- Engineer Utilization ---")
    for util in utilizations:
        print(
            f"{util.engineer_id} ({util.engineer_name:<6}): "
            f"{util.total_assigned_days:>4.1f} / {util.available_days:.1f} days "
            f"({util.utilization_percent:>5.2f}%, {util.assigned_tasks_count} tasks)"
        )

    print("\n--- Bottleneck Analysis ---")
    print(f"Primary Bottleneck: {bottleneck.engineer_id} ({bottleneck.engineer_name})")
    print(f"Details: {bottleneck.explanation}")

    print("\n--- Saved Outputs ---")
    print(f"CSV Schedule : {csv_path}")
    print(f"Gantt Chart  : {gantt_path}")


if __name__ == "__main__":
    run_scenario1()
