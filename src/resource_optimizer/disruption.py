"""Disruption definitions and state-splitting logic for Phase 3 (Scenario 2)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .models import CustomerOrder, EngineeringTask, ResourceDataset
from .scheduler import ScheduledTask, ScheduleResult


@dataclass(frozen=True)
class EngineerUnavailability:
    """Represents a planned or unplanned unavailability window for an engineer."""

    engineer_id: str
    start_day: float
    end_day: float
    reason: str = ""

    @property
    def start_half_days(self) -> int:
        """Convert start_day (1-indexed) to internal 0-indexed half-days."""
        return int(round((self.start_day - 1.0) * 2))

    @property
    def end_half_days(self) -> int:
        """Convert end_day (1-indexed) to internal 0-indexed half-days."""
        return int(round((self.end_day - 1.0) * 2))

    @property
    def duration_half_days(self) -> int:
        """Return unavailability duration in half-days."""
        return self.end_half_days - self.start_half_days


@dataclass(frozen=True)
class FrozenTaskSegment:
    """Represents work completed before the rescheduling cutoff that cannot change."""

    order_id: str
    task_name: str
    sequence_order: int
    assigned_engineer_id: str
    assigned_engineer_name: str
    start_half_days: int
    end_half_days: int
    duration_half_days: int
    is_secondary_skill: bool
    is_partial_completion: bool = False


@dataclass(frozen=True)
class RemainingTaskWork:
    """Represents unstarted or remaining partial work to schedule from cutoff onward."""

    order_id: str
    task: EngineeringTask
    chiller_capacity_tr: float
    release_half_days: int
    remaining_half_days_override: int | None = None
    pinned_engineer_id: str | None = None


def create_ord_105() -> CustomerOrder:
    """Create the urgent new customer order ORD-105 introduced on Day 3."""
    return CustomerOrder(
        order_id="ORD-105",
        chiller_capacity_tr=80.0,
        priority="Critical",
        weight=4,
        due_day=11,
        tasks=[
            EngineeringTask("Thermal Sizing", 1.0, 1, "ORD-105"),
            EngineeringTask("3D CAD Modeling", 2.0, 2, "ORD-105"),
            EngineeringTask("Sheet Metal & Piping", 1.0, 3, "ORD-105"),
            EngineeringTask("Electrical & PLC", 1.0, 4, "ORD-105"),
            EngineeringTask("2D Manufacturing Drawings", 1.0, 5, "ORD-105"),
        ],
    )


def get_scenario2_unavailability() -> list[EngineerUnavailability]:
    """Return Scenario 2 engineer unavailability: Anil (E1) unavailable Days 3-5."""
    # Days 3, 4, 5 span [Start_Day=3.0, End_Day=6.0) -> internal half-days [4, 10)
    return [
        EngineerUnavailability(
            engineer_id="E1",
            start_day=3.0,
            end_day=6.0,
            reason="Unavailable throughout Days 3-5; returns Day 6.",
        )
    ]


def partition_work_at_cutoff(
    baseline_result: ScheduleResult,
    baseline_orders: list[CustomerOrder],
    new_orders: list[CustomerOrder],
    reschedule_start_day: int = 3,
) -> tuple[list[FrozenTaskSegment], list[RemainingTaskWork]]:
    """Split baseline schedule into frozen completed work and remaining/new work.

    - Tasks ending on or before reschedule_start_day are fully frozen.
    - Tasks spanning reschedule_start_day are split into a frozen completed portion
      and a remaining-duration portion pinned to the same engineer from cutoff onward.
    - Unstarted tasks and new-order tasks are released at reschedule_start_day.
    """
    cutoff_hd = (reschedule_start_day - baseline_result.planning_start_day) * 2
    order_map = {o.order_id: o for o in baseline_orders}

    frozen_segments: list[FrozenTaskSegment] = []
    remaining_work: list[RemainingTaskWork] = []

    scheduled_by_key: dict[tuple[str, str], ScheduledTask] = {
        (t.order_id, t.task_name): t for t in baseline_result.scheduled_tasks
    }

    for order in baseline_orders:
        for task in sorted(order.tasks, key=lambda t: t.sequence_order):
            st = scheduled_by_key[(order.order_id, task.task_name)]

            if st.end_half_days <= cutoff_hd:
                # Fully completed before Day 3
                frozen_segments.append(
                    FrozenTaskSegment(
                        order_id=st.order_id,
                        task_name=st.task_name,
                        sequence_order=st.sequence_order,
                        assigned_engineer_id=st.assigned_engineer_id,
                        assigned_engineer_name=st.assigned_engineer_name,
                        start_half_days=st.start_half_days,
                        end_half_days=st.end_half_days,
                        duration_half_days=st.duration_half_days,
                        is_secondary_skill=st.is_secondary_skill,
                        is_partial_completion=False,
                    )
                )
            elif st.start_half_days < cutoff_hd < st.end_half_days:
                # Partially completed by end of Day 2
                completed_hd = cutoff_hd - st.start_half_days
                remaining_hd = st.end_half_days - cutoff_hd

                frozen_segments.append(
                    FrozenTaskSegment(
                        order_id=st.order_id,
                        task_name=st.task_name,
                        sequence_order=st.sequence_order,
                        assigned_engineer_id=st.assigned_engineer_id,
                        assigned_engineer_name=st.assigned_engineer_name,
                        start_half_days=st.start_half_days,
                        end_half_days=cutoff_hd,
                        duration_half_days=completed_hd,
                        is_secondary_skill=st.is_secondary_skill,
                        is_partial_completion=True,
                    )
                )
                remaining_work.append(
                    RemainingTaskWork(
                        order_id=order.order_id,
                        task=task,
                        chiller_capacity_tr=order.chiller_capacity_tr,
                        release_half_days=cutoff_hd,
                        remaining_half_days_override=remaining_hd,
                        pinned_engineer_id=st.assigned_engineer_id,
                    )
                )
            else:
                # Starts on or after Day 3
                remaining_work.append(
                    RemainingTaskWork(
                        order_id=order.order_id,
                        task=task,
                        chiller_capacity_tr=order.chiller_capacity_tr,
                        release_half_days=cutoff_hd,
                        remaining_half_days_override=None,
                        pinned_engineer_id=None,
                    )
                )

    for new_order in new_orders:
        for task in sorted(new_order.tasks, key=lambda t: t.sequence_order):
            remaining_work.append(
                RemainingTaskWork(
                    order_id=new_order.order_id,
                    task=task,
                    chiller_capacity_tr=new_order.chiller_capacity_tr,
                    release_half_days=cutoff_hd,
                    remaining_half_days_override=None,
                    pinned_engineer_id=None,
                )
            )

    return frozen_segments, remaining_work


def load_baseline_schedule_csv(
    csv_path: str | Path,
    dataset: "ResourceDataset",
) -> ScheduleResult:
    """Reconstruct a ScheduleResult directly from an exported Scenario 1 CSV file."""
    import pandas as pd
    from .models import ResourceDataset  # noqa: F401
    from .scheduler import OrderCompletionSummary

    df = pd.read_csv(csv_path)
    order_map = {o.order_id: o for o in dataset.orders}
    eng_by_id = {e.engineer_id: e for e in dataset.engineers}

    scheduled_tasks: list[ScheduledTask] = []
    max_end_hd = 0
    for _, row in df.iterrows():
        order_id = str(row["Order_ID"])
        task_name = str(row["Task_Name"])
        eng_str = str(row["Assigned_Engineer"])
        eng_id = eng_str.split(" ")[0].strip()
        eng = eng_by_id[eng_id]

        start_day = float(row["Start_Day"])
        end_day = float(row["End_Day"])
        duration_days = float(row["Duration_Days"])
        start_hd = int(round((start_day - dataset.planning_start_day) * 2))
        end_hd = int(round((end_day - dataset.planning_start_day) * 2))
        dur_hd = int(round(duration_days * 2))
        max_end_hd = max(max_end_hd, end_hd)

        order = order_map[order_id]
        seq_order = next(t.sequence_order for t in order.tasks if t.task_name == task_name)

        scheduled_tasks.append(
            ScheduledTask(
                order_id=order_id,
                task_name=task_name,
                sequence_order=seq_order,
                assigned_engineer_id=eng.engineer_id,
                assigned_engineer_name=eng.name,
                start_half_days=start_hd,
                end_half_days=end_hd,
                duration_half_days=dur_hd,
                start_day=start_day,
                end_day=end_day,
                duration_days=duration_days,
                is_secondary_skill=bool(row["Is_Secondary_Skill"]),
            )
        )

    order_summaries: list[OrderCompletionSummary] = []
    total_wt = 0.0
    for order in dataset.orders:
        final_end_hd = max(
            t.end_half_days for t in scheduled_tasks if t.order_id == order.order_id
        )
        comp_day = final_end_hd / 2.0
        tardiness = max(0.0, comp_day - order.due_day)
        wt = order.weight * tardiness
        total_wt += wt
        order_summaries.append(
            OrderCompletionSummary(
                order_id=order.order_id,
                chiller_capacity_tr=order.chiller_capacity_tr,
                priority=order.priority,
                weight=order.weight,
                due_day=order.due_day,
                completion_day=comp_day,
                tardiness_days=tardiness,
                weighted_tardiness=wt,
            )
        )

    return ScheduleResult(
        solver_status="OPTIMAL",
        is_optimal=True,
        objective_value=total_wt,
        best_objective_bound=total_wt,
        optimality_gap_percent=0.0,
        solver_execution_time_sec=0.0,
        planning_start_day=dataset.planning_start_day,
        makespan_days=max_end_hd / 2.0,
        scheduled_tasks=scheduled_tasks,
        order_summaries=order_summaries,
    )
