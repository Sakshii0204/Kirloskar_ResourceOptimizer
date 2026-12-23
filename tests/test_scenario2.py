"""Unit tests for Phase 3 – Scenario 2 disruption handling."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from resource_optimizer.data_loader import load_data
from resource_optimizer.disruption import (
    create_ord_105,
    load_baseline_schedule_csv,
    partition_work_at_cutoff,
)
from resource_optimizer.metrics import calculate_order_weighted_tardiness
from resource_optimizer.models import REQUIRED_TASK_SEQUENCE
from resource_optimizer.scenario2 import (
    COMPARISON_CSV_COLUMNS,
    SCENARIO2_CSV_COLUMNS,
    export_scenario2_outputs,
    solve_scenario2,
)
from resource_optimizer.scheduler import solve_schedule
from resource_optimizer.skill_manager import (
    SkillType,
    calculate_effective_duration,
    get_skill_type,
    is_engineer_eligible,
)
from resource_optimizer.validators import validate_orders

SAMPLE_DATA_PATH = ROOT_DIR / "data" / "sample_data.json"


def test_ord_105_validation() -> None:
    """Verify ORD-105 meets all Phase 1 domain validation rules."""
    ord_105 = create_ord_105()
    assert ord_105.order_id == "ORD-105"
    assert ord_105.chiller_capacity_tr == 80.0
    assert ord_105.priority == "Critical"
    assert ord_105.weight == 4
    assert ord_105.due_day == 11
    validate_orders([ord_105], planning_start_day=1)


def test_frozen_and_partial_tasks_preserve_completed_work() -> None:
    """Verify completed work before Day 3 is frozen and partial tasks keep remaining duration."""
    dataset = load_data(SAMPLE_DATA_PATH)
    s1 = solve_schedule(dataset)
    s2 = solve_scenario2(dataset, baseline_result=s1)

    frozen_records = [r for r in s2.task_records if r.is_frozen]
    assert len(frozen_records) >= 1

    # ORD-101 Thermal Sizing completed on Day 2 (1.0 -> 2.0) must be unchanged
    ord101_ts = next(
        r for r in s2.task_records if r.order_id == "ORD-101" and r.task_name == "Thermal Sizing"
    )
    assert ord101_ts.is_frozen is True
    assert ord101_ts.assigned_engineer_id == "E1"
    assert ord101_ts.start_day == 1.0
    assert ord101_ts.end_day == 2.0

    # Partially completed tasks must have sum of frozen + remaining == Scenario 1 duration
    s1_by_key = {(t.order_id, t.task_name): t for t in s1.scheduled_tasks}
    frozen_segs, remaining_work = partition_work_at_cutoff(
        s1, dataset.orders, [create_ord_105()], reschedule_start_day=3
    )
    partial_keys = {(seg.order_id, seg.task_name) for seg in frozen_segs if seg.is_partial_completion}
    assert len(partial_keys) >= 1

    for order_id, task_name in partial_keys:
        matching = [
            r for r in s2.task_records if r.order_id == order_id and r.task_name == task_name
        ]
        assert len(matching) == 2
        frozen_part = next(r for r in matching if r.is_frozen)
        rem_part = next(r for r in matching if not r.is_frozen)
        assert frozen_part.end_day == 3.0
        assert rem_part.start_day >= 3.0
        assert frozen_part.duration_days + rem_part.duration_days == s1_by_key[(order_id, task_name)].duration_days


def test_anil_unavailable_days_3_to_5_and_available_from_day_6() -> None:
    """Verify Anil (E1) has zero work in [3.0, 6.0) and can work from Day 6.0 onward."""
    dataset = load_data(SAMPLE_DATA_PATH)
    s2 = solve_scenario2(dataset)

    anil_tasks = [r for r in s2.task_records if r.assigned_engineer_id == "E1"]
    assert len(anil_tasks) >= 2
    for task in anil_tasks:
        # Must not overlap [3.0, 6.0)
        assert task.end_day <= 3.0 or task.start_day >= 6.0

    # Specifically ORD-103 Thermal Sizing (500 TR) must resume on/after Day 6.0
    ord103_ts_rem = next(
        r
        for r in s2.task_records
        if r.order_id == "ORD-103" and r.task_name == "Thermal Sizing" and not r.is_frozen
    )
    assert ord103_ts_rem.assigned_engineer_id == "E1"
    assert ord103_ts_rem.start_day >= 6.0


def test_scenario2_precedence_no_overlap_and_skill_eligibility() -> None:
    """Verify precedence, no engineer overlap, skill eligibility, and secondary durations."""
    dataset = load_data(SAMPLE_DATA_PATH)
    s2 = solve_scenario2(dataset)

    eng_map = {e.engineer_id: e for e in s2.engineers}
    order_map = {o.order_id: o for o in s2.all_orders}

    # 1. ORD-105 has all 5 stages scheduled
    ord105_tasks = [r for r in s2.task_records if r.order_id == "ORD-105"]
    assert [r.task_name for r in ord105_tasks] == list(REQUIRED_TASK_SEQUENCE)
    assert all(r.start_day >= 3.0 for r in ord105_tasks)

    # 2. Precedence within each order
    for order in s2.all_orders:
        order_recs = [r for r in s2.task_records if r.order_id == order.order_id]
        for prev_r, next_r in zip(order_recs, order_recs[1:]):
            assert prev_r.end_half_days <= next_r.start_half_days

    # 3. No engineer overlaps
    by_eng: dict[str, list] = {}
    for r in s2.task_records:
        by_eng.setdefault(r.assigned_engineer_id, []).append(r)
    for eng_id, recs in by_eng.items():
        ordered = sorted(recs, key=lambda x: (x.start_half_days, x.end_half_days))
        for prev_r, next_r in zip(ordered, ordered[1:]):
            assert prev_r.end_half_days <= next_r.start_half_days, f"Overlap on {eng_id}"

    # 4. Skill eligibility & unsplit task durations
    count_by_key: dict[tuple[str, str], int] = {}
    for r in s2.task_records:
        count_by_key[(r.order_id, r.task_name)] = count_by_key.get((r.order_id, r.task_name), 0) + 1
        eng = eng_map[r.assigned_engineer_id]
        order = order_map[r.order_id]
        assert is_engineer_eligible(eng, r.task_name, order.chiller_capacity_tr)
        if r.assigned_engineer_id == "E3" and r.task_name == "Thermal Sizing":
            assert order.chiller_capacity_tr <= 200

    for r in s2.task_records:
        if count_by_key[(r.order_id, r.task_name)] == 1:
            eng = eng_map[r.assigned_engineer_id]
            order = order_map[r.order_id]
            orig_task = next(t for t in order.tasks if t.task_name == r.task_name)
            expected_dur = calculate_effective_duration(eng, orig_task, order.chiller_capacity_tr)
            expected_sec = get_skill_type(eng, r.task_name) == SkillType.SECONDARY
            assert r.duration_days == expected_dur
            assert r.is_secondary_skill is expected_sec


def test_scenario2_weighted_tardiness_and_comparison() -> None:
    """Verify independent weighted tardiness recalculation and comparison rows."""
    dataset = load_data(SAMPLE_DATA_PATH)
    s2 = solve_scenario2(dataset)

    recomputed = calculate_order_weighted_tardiness(s2.rescheduled_result.order_summaries)
    assert s2.rescheduled_result.objective_value == recomputed
    assert s2.rescheduled_result.solver_status in ("OPTIMAL", "FEASIBLE")

    comp_by_id = {row["Order_ID"]: row for row in s2.comparison_rows}
    assert set(comp_by_id.keys()) == {"ORD-101", "ORD-102", "ORD-103", "ORD-104", "ORD-105"}
    assert comp_by_id["ORD-105"]["Scenario1_Completion_Day"] == "N/A"
    assert comp_by_id["ORD-105"]["Slipped_Vs_Scenario1"] == "N/A (New Order)"


def test_scenario2_outputs_exported_and_scenario1_unchanged(tmp_path: Path) -> None:
    """Verify Scenario 2 output schemas and ensure Scenario 1 remains unaffected."""
    dataset = load_data(SAMPLE_DATA_PATH)
    s1 = solve_schedule(dataset)
    assert s1.solver_status == "OPTIMAL"
    assert s1.objective_value == 12.5

    s2 = solve_scenario2(dataset, baseline_result=s1)
    paths = export_scenario2_outputs(
        s2,
        schedule_csv_path=tmp_path / "scenario2_schedule.csv",
        comparison_csv_path=tmp_path / "scenario_comparison.csv",
        metrics_json_path=tmp_path / "scenario2_metrics.json",
        gantt_png_path=tmp_path / "scenario2_gantt.png",
    )

    df_sched = pd.read_csv(paths["schedule_csv"])
    assert list(df_sched.columns) == SCENARIO2_CSV_COLUMNS

    df_comp = pd.read_csv(paths["comparison_csv"])
    assert list(df_comp.columns) == COMPARISON_CSV_COLUMNS
    assert len(df_comp) == 7
    assert "TOTAL (Original 4 Orders)" in set(df_comp["Order_ID"])
    assert "TOTAL (All 5 Orders incl. ORD-105)" in set(df_comp["Order_ID"])

    metrics_data = json.loads(paths["metrics_json"].read_text(encoding="utf-8"))
    assert metrics_data["total_weighted_tardiness"] == s2.rescheduled_result.objective_value
    assert "comparison_totals" in metrics_data
    assert paths["gantt_png"].stat().st_size > 1000


def test_load_baseline_csv_matches_scenario1_completion_days() -> None:
    """Verify loading Scenario 1 CSV preserves exact baseline completion days."""
    s1_csv = ROOT_DIR / "outputs" / "scenario1_schedule.csv"
    if not s1_csv.exists():
        return
    dataset = load_data(SAMPLE_DATA_PATH)
    loaded = load_baseline_schedule_csv(s1_csv, dataset)
    comp = {s.order_id: s.completion_day for s in loaded.order_summaries}
    assert comp == {
        "ORD-101": 8.5,
        "ORD-102": 12.5,
        "ORD-103": 18.0,
        "ORD-104": 18.5,
    }


def test_scenario2_is_deterministic_across_repeated_runs() -> None:
    """Verify repeated Scenario 2 solves produce identical schedules and objectives."""
    dataset = load_data(SAMPLE_DATA_PATH)
    s1_a = solve_schedule(dataset)
    s2_a = solve_scenario2(dataset, baseline_result=s1_a)

    s1_b = solve_schedule(dataset)
    s2_b = solve_scenario2(dataset, baseline_result=s1_b)

    assert s2_a.rescheduled_result.objective_value == s2_b.rescheduled_result.objective_value
    assert s2_a.rescheduled_result.makespan_days == s2_b.rescheduled_result.makespan_days
    assert s2_a.task_records == s2_b.task_records
    assert s2_a.comparison_rows == s2_b.comparison_rows
