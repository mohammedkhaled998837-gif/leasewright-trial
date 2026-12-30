"""Rent schedules: turning a base rent plus escalation steps into dated amounts.

The schedule is derived, never stored, so a corrected escalation immediately
changes every future period. Each step starts on its effective date and runs to
the day before the next one, which means a lookup for any day returns exactly
one amount and the steps tile the term without gaps or overlaps.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from leasewright.errors import RuleViolation, UnusableInput
from leasewright.models.enums import EscalationKind
from leasewright.models.lease import Escalation
from leasewright.money import Cents, RoundingMode, apply_rate

BASE_POINTS = Decimal(10_000)
CHANGE_NEVER_BELOW = -10_000


@dataclass(frozen=True)
class RentStep:
    """One constant rent amount over a closed date range."""

    start: date
    end: date | None
    amount_cents: Cents


def build_schedule(
    *,
    lease_code: str,
    start_date: date,
    base_rent_cents: Cents,
    escalations: Sequence[Escalation],
    term_end: date | None,
    cpi_readings: Mapping[date, int] | None = None,
    mode: RoundingMode = RoundingMode.HALF_UP,
) -> list[RentStep]:
    """Build the dated rent steps for a lease.

    ``cpi_readings`` maps an escalation's effective date to the index change in
    basis points. A CPI step with no reading is refused: guessing zero would
    quietly bill the old rent for another year.
    """
    if base_rent_cents < 0:
        raise UnusableInput("base rent must not be negative", field="base_rent_cents")
    readings = cpi_readings or {}
    ordered = sorted(escalations, key=lambda item: item.effective_date)
    _refuse_bad_sequence(lease_code, start_date, ordered)
    steps: list[RentStep] = []
    current = base_rent_cents
    cursor = start_date
    for escalation in ordered:
        steps.append(RentStep(cursor, escalation.effective_date - timedelta(days=1), current))
        current = _apply_escalation(lease_code, escalation, current, readings=readings, mode=mode)
        cursor = escalation.effective_date
    steps.append(RentStep(cursor, term_end, current))
    return steps


def _refuse_bad_sequence(
    lease_code: str, start_date: date, escalations: Sequence[Escalation]
) -> None:
    seen: set[date] = set()
    for escalation in escalations:
        if escalation.effective_date <= start_date:
            raise RuleViolation(
                f"escalation on {escalation.effective_date} is not after the lease start "
                f"{start_date} on {lease_code}",
                lease_code=lease_code,
                effective_date=escalation.effective_date.isoformat(),
            )
        if escalation.effective_date in seen:
            raise RuleViolation(
                f"two escalations share the date {escalation.effective_date} on {lease_code}",
                lease_code=lease_code,
                effective_date=escalation.effective_date.isoformat(),
            )
        seen.add(escalation.effective_date)


def _apply_escalation(
    lease_code: str,
    escalation: Escalation,
    current: Cents,
    *,
    readings: Mapping[date, int],
    mode: RoundingMode,
) -> Cents:
    if escalation.kind is EscalationKind.FIXED_PERCENT:
        if escalation.percent_bp is None:
            raise RuleViolation(
                f"escalation on {lease_code} is a percent step with no percentage",
                lease_code=lease_code,
            )
        return _grow(current, escalation.percent_bp, mode)
    if escalation.kind is EscalationKind.FIXED_AMOUNT:
        if escalation.amount_cents is None:
            raise RuleViolation(
                f"escalation on {lease_code} is an amount step with no amount",
                lease_code=lease_code,
            )
        return current + escalation.amount_cents
    reading = readings.get(escalation.effective_date)
    if reading is None:
        raise RuleViolation(
            f"no CPI reading recorded for {escalation.effective_date} on {lease_code}",
            lease_code=lease_code,
            effective_date=escalation.effective_date.isoformat(),
        )
    change = _clamp_to_band(reading, escalation)
    return _grow(current, change, mode)


def _grow(current: Cents, change_bp: int, mode: RoundingMode) -> Cents:
    """Grow an amount by a basis-point change in one rounding step.

    The multiplication is done on the grossed-up factor rather than as
    ``current + current * rate`` so a single rounding decides the new rent;
    two roundings would let a cent drift each year and never reconcile.
    """
    return apply_rate(current, Decimal(BASE_POINTS + change_bp) / BASE_POINTS, mode=mode)


def _clamp_to_band(reading: int, escalation: Escalation) -> int:
    """Apply a CPI floor and cap, in basis points, to the index reading."""
    change = reading
    if escalation.floor_bp is not None:
        change = max(change, escalation.floor_bp)
    if escalation.cap_bp is not None:
        change = min(change, escalation.cap_bp)
    if change < CHANGE_NEVER_BELOW:
        raise RuleViolation(f"CPI change {change} would take rent below zero", reading=reading)
    return change


def rent_on(schedule: Sequence[RentStep], day: date) -> Cents:
    """The rent in force on ``day``; refuses a day outside the schedule."""
    for step in schedule:
        if step.start <= day and (step.end is None or day <= step.end):
            return step.amount_cents
    raise RuleViolation(f"no rent step covers {day}", day=day.isoformat())


def steps_within(schedule: Sequence[RentStep], start: date, end: date) -> list[RentStep]:
    """Clip the schedule to a date range, dropping steps with no overlap."""
    clipped: list[RentStep] = []
    for step in schedule:
        step_end = step.end or date.max
        if step_end < start or step.start > end:
            continue
        clipped.append(RentStep(max(step.start, start), min(step_end, end), step.amount_cents))
    return clipped
