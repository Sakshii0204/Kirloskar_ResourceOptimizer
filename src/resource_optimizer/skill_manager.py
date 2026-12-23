"""Skill eligibility and effective task duration calculation for engineering resources."""

from __future__ import annotations

from enum import Enum
from typing import Optional

from .models import Engineer, EngineeringTask, days_to_half_days, half_days_to_days


class SkillType(str, Enum):
    """Indicates whether an assignment uses an engineer's primary or secondary skill."""

    PRIMARY = "primary"
    SECONDARY = "secondary"


def get_skill_type(engineer: Engineer, task_name: str) -> Optional[SkillType]:
    """Return whether task_name is a primary or secondary skill for the engineer, or None."""
    if task_name in engineer.primary_skills:
        return SkillType.PRIMARY
    if task_name in engineer.secondary_skills:
        return SkillType.SECONDARY
    return None


def is_engineer_eligible(
    engineer: Engineer,
    task_name: str,
    chiller_capacity_tr: float,
) -> bool:
    """Check if an engineer can perform task_name for a given chiller capacity."""
    skill_type = get_skill_type(engineer, task_name)
    if skill_type is None:
        return False

    restriction = engineer.skill_restrictions.get(task_name, {})
    max_capacity = restriction.get("max_capacity_tr")
    if max_capacity is not None and chiller_capacity_tr > max_capacity:
        return False

    min_capacity = restriction.get("min_capacity_tr")
    if min_capacity is not None and chiller_capacity_tr < min_capacity:
        return False

    return True


def get_eligible_engineers(
    engineers: list[Engineer],
    task_name: str,
    chiller_capacity_tr: float,
) -> list[Engineer]:
    """Return all engineers eligible to perform task_name at chiller_capacity_tr."""
    return [
        eng for eng in engineers if is_engineer_eligible(eng, task_name, chiller_capacity_tr)
    ]


def calculate_effective_half_days(original_duration_days: float, skill_type: SkillType) -> int:
    """Calculate effective task duration in integer half-day units.

    Primary skill duration equals the original duration.
    Secondary skill duration is original * 1.25, rounded UP to the nearest 0.5 day.
    """
    if original_duration_days <= 0:
        raise ValueError(
            f"Task duration must be positive, got {original_duration_days}."
        )

    orig_half_days = days_to_half_days(original_duration_days)
    if orig_half_days <= 0:
        raise ValueError(
            f"Task duration {original_duration_days} rounds to non-positive half-days."
        )

    if skill_type == SkillType.PRIMARY:
        return orig_half_days

    if skill_type == SkillType.SECONDARY:
        # 1.25x in half-days = ceil(orig_half_days * 5 / 4)
        return (orig_half_days * 5 + 3) // 4

    raise ValueError(f"Unsupported skill type: {skill_type}")


def calculate_effective_duration(
    engineer: Engineer,
    task: EngineeringTask,
    chiller_capacity_tr: float,
) -> float:
    """Calculate effective working days for an engineer on a task, enforcing eligibility."""
    skill_type = get_skill_type(engineer, task.task_name)
    if skill_type is None:
        raise ValueError(
            f"Engineer {engineer.engineer_id} ({engineer.name}) lacks skill '{task.task_name}'."
        )

    if not is_engineer_eligible(engineer, task.task_name, chiller_capacity_tr):
        restriction = engineer.skill_restrictions.get(task.task_name, {})
        raise ValueError(
            f"Engineer {engineer.engineer_id} ({engineer.name}) is not eligible for "
            f"'{task.task_name}' at {chiller_capacity_tr} TR (restriction: {restriction})."
        )

    effective_half_days = calculate_effective_half_days(task.duration_days, skill_type)
    return half_days_to_days(effective_half_days)
