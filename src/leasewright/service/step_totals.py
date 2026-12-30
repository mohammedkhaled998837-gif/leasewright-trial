"""The rent steps added up per property, which is where a budget sees rent grow."""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.money import Cents
from leasewright.service.escalation_calendar import EscalationStep


@dataclass(frozen=True)
class PropertySteps:
    """One property's rent steps inside the window: how many, and what they add a month."""

    property_code: str
    steps: int
    leases: int
    step_cents: Cents


def steps_by_property(rows: list[EscalationStep]) -> list[PropertySteps]:
    """The steps per property, largest addition first, so a budget sees where rent grows."""
    grouped: dict[str, list[EscalationStep]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertySteps(
                property_code=property_code,
                steps=len(lines),
                leases=len({line.lease_code for line in lines}),
                step_cents=sum(line.step_cents for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.step_cents, item.property_code),
    )


@dataclass(frozen=True)
class MonthSteps:
    """One month's rent steps: how many land, and what they add a month."""

    month: str
    steps: int
    leases: int
    step_cents: Cents


def steps_by_month(rows: list[EscalationStep]) -> list[MonthSteps]:
    """The steps per month they take effect in, earliest month first."""
    grouped: dict[str, list[EscalationStep]] = {}
    for row in rows:
        grouped.setdefault(row.effective_date.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            MonthSteps(
                month=month,
                steps=len(items),
                leases=len({item.lease_code for item in items}),
                step_cents=sum(item.step_cents for item in items),
            )
            for month, items in grouped.items()
        ),
        key=lambda item: item.month,
    )


__all__ = ["MonthSteps", "PropertySteps", "steps_by_month", "steps_by_property"]
