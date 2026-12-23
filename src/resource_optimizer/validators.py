"""Validation rules for customer orders, tasks, and engineering team records."""

from __future__ import annotations

from .models import (
    PRIORITY_WEIGHTS,
    REQUIRED_TASK_SEQUENCE,
    VALID_PRIORITIES,
    VALID_SKILLS,
    CustomerOrder,
    Engineer,
    ResourceDataset,
)


class ValidationError(Exception):
    """Raised when input data violates domain validation rules."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        message = "Validation failed:\n" + "\n".join(f"  - {err}" for err in errors)
        super().__init__(message)


def validate_orders(
    orders: list[CustomerOrder],
    planning_start_day: int = 1,
    required_sequence: tuple[str, ...] = REQUIRED_TASK_SEQUENCE,
) -> None:
    """Validate customer orders, capacities, priorities, due dates, and task workflows."""
    errors: list[str] = []

    if not orders:
        errors.append("Orders list cannot be empty.")

    seen_order_ids: set[str] = set()
    for order in orders:
        if not order.order_id or not order.order_id.strip():
            errors.append("Encountered order with empty order_id.")
        elif order.order_id in seen_order_ids:
            errors.append(f"Duplicate order_id detected: '{order.order_id}'.")
        else:
            seen_order_ids.add(order.order_id)

        if order.chiller_capacity_tr <= 0:
            errors.append(
                f"Order '{order.order_id}': chiller_capacity_tr must be positive, "
                f"got {order.chiller_capacity_tr}."
            )

        if order.priority not in VALID_PRIORITIES:
            errors.append(
                f"Order '{order.order_id}': invalid priority '{order.priority}'. "
                f"Expected one of {sorted(VALID_PRIORITIES)}."
            )
        elif order.weight != PRIORITY_WEIGHTS[order.priority]:
            errors.append(
                f"Order '{order.order_id}': weight {order.weight} does not match "
                f"priority '{order.priority}' (expected {PRIORITY_WEIGHTS[order.priority]})."
            )

        if order.due_day < planning_start_day or order.due_day <= 0:
            errors.append(
                f"Order '{order.order_id}': due_day ({order.due_day}) must be positive "
                f"and >= planning_start_day ({planning_start_day})."
            )

        # Validate workflow completeness and exact sequence
        if len(order.tasks) != len(required_sequence):
            errors.append(
                f"Order '{order.order_id}': expected {len(required_sequence)} workflow tasks, "
                f"got {len(order.tasks)}."
            )
        else:
            for idx, (task, expected_name) in enumerate(zip(order.tasks, required_sequence), start=1):
                if task.task_name != expected_name:
                    errors.append(
                        f"Order '{order.order_id}': task #{idx} is '{task.task_name}', "
                        f"expected '{expected_name}'."
                    )
                if task.sequence_order != idx:
                    errors.append(
                        f"Order '{order.order_id}': task '{task.task_name}' has sequence_order "
                        f"{task.sequence_order}, expected {idx}."
                    )
                if task.duration_days <= 0:
                    errors.append(
                        f"Order '{order.order_id}': task '{task.task_name}' duration_days must be "
                        f"positive, got {task.duration_days}."
                    )

    if errors:
        raise ValidationError(errors)


def validate_engineers(engineers: list[Engineer]) -> None:
    """Validate engineer IDs, skill definitions, speeds, and capacity restrictions."""
    errors: list[str] = []

    if not engineers:
        errors.append("Engineers list cannot be empty.")

    seen_engineer_ids: set[str] = set()
    for eng in engineers:
        if not eng.engineer_id or not eng.engineer_id.strip():
            errors.append("Encountered engineer with empty engineer_id.")
        elif eng.engineer_id in seen_engineer_ids:
            errors.append(f"Duplicate engineer_id detected: '{eng.engineer_id}'.")
        else:
            seen_engineer_ids.add(eng.engineer_id)

        if not eng.name or not eng.name.strip():
            errors.append(f"Engineer '{eng.engineer_id}': name cannot be empty.")

        if not eng.primary_skills:
            errors.append(f"Engineer '{eng.engineer_id}': must have at least one primary skill.")

        for skill in eng.primary_skills:
            if skill not in VALID_SKILLS:
                errors.append(
                    f"Engineer '{eng.engineer_id}': unknown primary skill '{skill}'."
                )

        for skill in eng.secondary_skills:
            if skill not in VALID_SKILLS:
                errors.append(
                    f"Engineer '{eng.engineer_id}': unknown secondary skill '{skill}'."
                )

        overlap = set(eng.primary_skills) & set(eng.secondary_skills)
        if overlap:
            errors.append(
                f"Engineer '{eng.engineer_id}': skills cannot be both primary and secondary: "
                f"{sorted(overlap)}."
            )

        if eng.primary_speed <= 0:
            errors.append(
                f"Engineer '{eng.engineer_id}': primary_speed must be positive, "
                f"got {eng.primary_speed}."
            )

        if eng.secondary_skills and (eng.secondary_speed is None or eng.secondary_speed <= 0):
            errors.append(
                f"Engineer '{eng.engineer_id}': secondary_speed must be positive when "
                f"secondary_skills are defined."
            )

        for skill_name, restriction in eng.skill_restrictions.items():
            if skill_name not in eng.primary_skills and skill_name not in eng.secondary_skills:
                errors.append(
                    f"Engineer '{eng.engineer_id}': restriction defined for unassigned skill "
                    f"'{skill_name}'."
                )
            max_cap = restriction.get("max_capacity_tr")
            if max_cap is not None and max_cap <= 0:
                errors.append(
                    f"Engineer '{eng.engineer_id}': max_capacity_tr for '{skill_name}' "
                    f"must be positive, got {max_cap}."
                )

    if errors:
        raise ValidationError(errors)


def validate_dataset(dataset: ResourceDataset) -> None:
    """Validate the entire loaded Phase 1 dataset."""
    errors: list[str] = []

    if dataset.planning_start_day <= 0:
        errors.append(
            f"planning_start_day must be positive, got {dataset.planning_start_day}."
        )

    if tuple(dataset.required_task_sequence) != REQUIRED_TASK_SEQUENCE:
        errors.append(
            f"required_task_sequence {dataset.required_task_sequence} does not match "
            f"expected {REQUIRED_TASK_SEQUENCE}."
        )

    for fn in (
        lambda: validate_orders(
            dataset.orders,
            planning_start_day=dataset.planning_start_day,
            required_sequence=dataset.required_task_sequence,
        ),
        lambda: validate_engineers(dataset.engineers),
    ):
        try:
            fn()
        except ValidationError as exc:
            errors.extend(exc.errors)

    if errors:
        raise ValidationError(errors)
