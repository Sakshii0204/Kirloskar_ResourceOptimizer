"""Domain data models for the Kirloskar Resource Optimizer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

REQUIRED_TASK_SEQUENCE: tuple[str, ...] = (
    "Thermal Sizing",
    "3D CAD Modeling",
    "Sheet Metal & Piping",
    "Electrical & PLC",
    "2D Manufacturing Drawings",
)

VALID_SKILLS: frozenset[str] = frozenset(REQUIRED_TASK_SEQUENCE)

VALID_PRIORITIES: frozenset[str] = frozenset({"Low", "Medium", "High", "Critical"})

PRIORITY_WEIGHTS: dict[str, int] = {
    "Low": 1,
    "Medium": 1,
    "High": 2,
    "Critical": 4,
}


def days_to_half_days(days: float) -> int:
    """Convert working days to integer half-day units (1 day = 2 half-days)."""
    return int(round(days * 2))


def half_days_to_days(half_days: int) -> float:
    """Convert integer half-day units back to working days."""
    return half_days / 2.0


@dataclass(frozen=True)
class EngineeringTask:
    """Represents a single sequential engineering task within a customer order."""

    task_name: str
    duration_days: float
    sequence_order: int
    order_id: str = ""

    @property
    def duration_half_days(self) -> int:
        """Return task duration in integer half-day units."""
        return days_to_half_days(self.duration_days)


@dataclass
class CustomerOrder:
    """Represents a chiller customer order and its five sequential tasks."""

    order_id: str
    chiller_capacity_tr: float
    priority: str
    weight: int
    due_day: int
    tasks: list[EngineeringTask] = field(default_factory=list)


@dataclass
class Engineer:
    """Represents an engineering team member with primary/secondary skills and constraints."""

    engineer_id: str
    name: str
    role: str
    primary_skills: list[str] = field(default_factory=list)
    primary_speed: float = 1.0
    secondary_skills: list[str] = field(default_factory=list)
    secondary_speed: Optional[float] = None
    skill_restrictions: dict[str, dict[str, Any]] = field(default_factory=dict)
    notes: str = ""


@dataclass
class ResourceDataset:
    """Container for all loaded Phase 1 input data."""

    planning_start_day: int
    orders: list[CustomerOrder]
    engineers: list[Engineer]
    required_task_sequence: tuple[str, ...] = REQUIRED_TASK_SEQUENCE
