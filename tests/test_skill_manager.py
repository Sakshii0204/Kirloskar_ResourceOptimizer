"""Unit tests for skill_manager module."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from resource_optimizer.data_loader import load_engineers
from resource_optimizer.models import EngineeringTask
from resource_optimizer.skill_manager import (
    SkillType,
    calculate_effective_duration,
    calculate_effective_half_days,
    get_eligible_engineers,
    get_skill_type,
    is_engineer_eligible,
)

SAMPLE_DATA_PATH = ROOT_DIR / "data" / "sample_data.json"


@pytest.fixture
def engineers_by_id():
    return {eng.engineer_id: eng for eng in load_engineers(SAMPLE_DATA_PATH)}


def test_primary_skill_eligibility(engineers_by_id) -> None:
    """Verify primary skill identification and eligibility."""
    anil = engineers_by_id["E1"]
    priya = engineers_by_id["E2"]
    vikram = engineers_by_id["E5"]

    assert get_skill_type(anil, "Thermal Sizing") == SkillType.PRIMARY
    assert is_engineer_eligible(anil, "Thermal Sizing", 500) is True
    assert is_engineer_eligible(anil, "3D CAD Modeling", 50) is False

    assert get_skill_type(priya, "3D CAD Modeling") == SkillType.PRIMARY
    assert get_skill_type(priya, "Sheet Metal & Piping") == SkillType.PRIMARY
    assert is_engineer_eligible(priya, "3D CAD Modeling", 500) is True

    assert get_skill_type(vikram, "Electrical & PLC") == SkillType.PRIMARY
    assert is_engineer_eligible(vikram, "Electrical & PLC", 500) is True
    assert is_engineer_eligible(vikram, "2D Manufacturing Drawings", 100) is False


def test_secondary_skill_eligibility(engineers_by_id) -> None:
    """Verify secondary skill identification and eligibility."""
    priya = engineers_by_id["E2"]
    sneha = engineers_by_id["E4"]

    assert get_skill_type(priya, "2D Manufacturing Drawings") == SkillType.SECONDARY
    assert is_engineer_eligible(priya, "2D Manufacturing Drawings", 500) is True

    assert get_skill_type(sneha, "Sheet Metal & Piping") == SkillType.SECONDARY
    assert is_engineer_eligible(sneha, "Sheet Metal & Piping", 500) is True


def test_rohan_thermal_capacity_restriction(engineers_by_id) -> None:
    """Rohan can perform Thermal Sizing only for chillers <= 200 TR."""
    rohan = engineers_by_id["E3"]
    all_engineers = list(engineers_by_id.values())

    assert get_skill_type(rohan, "Thermal Sizing") == SkillType.SECONDARY
    assert is_engineer_eligible(rohan, "Thermal Sizing", 50) is True
    assert is_engineer_eligible(rohan, "Thermal Sizing", 200) is True
    assert is_engineer_eligible(rohan, "Thermal Sizing", 201) is False
    assert is_engineer_eligible(rohan, "Thermal Sizing", 500) is False

    # For 500 TR, only Anil is eligible for Thermal Sizing
    eligible_500 = get_eligible_engineers(all_engineers, "Thermal Sizing", 500)
    assert [e.engineer_id for e in eligible_500] == ["E1"]

    # For 200 TR, both Anil and Rohan are eligible for Thermal Sizing
    eligible_200 = get_eligible_engineers(all_engineers, "Thermal Sizing", 200)
    assert [e.engineer_id for e in eligible_200] == ["E1", "E3"]


@pytest.mark.parametrize(
    ("original_days", "expected_days", "expected_half_days"),
    [
        (1, 1.5, 3),
        (2, 2.5, 5),
        (3, 4.0, 8),
        (4, 5.0, 10),
    ],
)
def test_secondary_duration_calculation_and_rounding(
    original_days: float,
    expected_days: float,
    expected_half_days: int,
    engineers_by_id,
) -> None:
    """Verify secondary skill duration = original * 1.25 rounded UP to nearest 0.5 day."""
    assert calculate_effective_half_days(original_days, SkillType.SECONDARY) == expected_half_days

    priya = engineers_by_id["E2"]
    task = EngineeringTask(
        task_name="2D Manufacturing Drawings",
        duration_days=original_days,
        sequence_order=5,
        order_id="ORD-TEST",
    )
    assert calculate_effective_duration(priya, task, chiller_capacity_tr=100) == expected_days


def test_primary_duration_matches_original(engineers_by_id) -> None:
    """Verify primary skill effective duration equals original duration."""
    anil = engineers_by_id["E1"]
    task = EngineeringTask(
        task_name="Thermal Sizing",
        duration_days=3,
        sequence_order=1,
        order_id="ORD-103",
    )
    assert calculate_effective_duration(anil, task, chiller_capacity_tr=500) == 3.0


def test_ineligible_duration_calculation_raises_error(engineers_by_id) -> None:
    """Verify calculating duration for an ineligible engineer/task raises ValueError."""
    rohan = engineers_by_id["E3"]
    task_500 = EngineeringTask(
        task_name="Thermal Sizing",
        duration_days=3,
        sequence_order=1,
        order_id="ORD-103",
    )
    with pytest.raises(ValueError, match="not eligible"):
        calculate_effective_duration(rohan, task_500, chiller_capacity_tr=500)
