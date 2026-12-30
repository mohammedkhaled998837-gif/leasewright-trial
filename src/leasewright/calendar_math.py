"""Calendar arithmetic for billing periods.

Leases do not start on the first of a month and do not end on the last, so the
engine needs one place that decides what a period is, how many days it holds,
and what fraction of a month it represents. Every proration in the tool goes
through :func:`period_fraction`, which keeps the same basis for charges,
credits and CAM allocations; two different bases in one invoice would not
reconcile.

Periods are inclusive on both ends everywhere: a lease from 2026-01-15 to
2026-02-14 holds 31 days, and a month period is its first through last day.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from fractions import Fraction

from leasewright.constants import MAX_BILLING_DAY, MIN_BILLING_DAY, MONTHS_PER_YEAR
from leasewright.errors import UnusableInput

DAYS_PER_MONTH_30 = 30


class ProrationBasis(str, Enum):
    """The day-count convention a lease bills on.

    Each basis answers one question only: what share of a monthly period a
    part-month represents. A full calendar month is exactly 1 under all three,
    which is what lets an invoice reconcile across mixed bases.
    """

    ACTUAL_ACTUAL = "actual_actual"
    ACTUAL_30 = "actual_30"
    THIRTY_360 = "thirty_360"

    @classmethod
    def coerce(cls, value: ProrationBasis | str, *, field: str) -> ProrationBasis:
        """Accept either a member or the text a CLI or CSV row carries."""
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value).strip().lower())
        except ValueError as exc:
            allowed = ", ".join(sorted(member.value for member in cls))
            raise UnusableInput(
                f"{field} must be one of: {allowed}", field=field, value=str(value)
            ) from exc


@dataclass(frozen=True, order=True)
class Period:
    """A date range, inclusive at both ends."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise UnusableInput(
                f"period ends before it starts: {self.start} to {self.end}",
                start=self.start.isoformat(),
                end=self.end.isoformat(),
            )

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def overlaps(self, other: Period) -> bool:
        return self.start <= other.end and other.start <= self.end

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end

    def clip(self, bounds: Period) -> Period | None:
        """The part of this period inside ``bounds``, or ``None`` when disjoint."""
        start = max(self.start, bounds.start)
        end = min(self.end, bounds.end)
        return Period(start, end) if start <= end else None


def month_start(day: date) -> date:
    return day.replace(day=1)


def month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def month_period(year: int, month: int) -> Period:
    """The calendar month as a period."""
    if not 1 <= month <= MONTHS_PER_YEAR:
        raise UnusableInput(f"month out of range: {month}")
    last = calendar.monthrange(year, month)[1]
    return Period(date(year, month, 1), date(year, month, last))


def is_month_end(day: date) -> bool:
    return day.day == calendar.monthrange(day.year, day.month)[1]


def days_inclusive(start: date, end: date) -> int:
    """Day count including both endpoints; refuses a reversed range."""
    if end < start:
        raise UnusableInput(f"range ends before it starts: {start} to {end}")
    return (end - start).days + 1


def add_months(day: date, months: int) -> date:
    """Shift by whole months, clamping to the end of the target month.

    Clamping is what makes a lease that starts on the 31st bill correctly in
    February instead of spilling into March.
    """
    zero_based = day.month - 1 + months
    year = day.year + zero_based // 12
    month = zero_based % 12 + 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def align_to_billing_day(day: date, billing_day: int) -> date:
    """The first billing date on or after ``day`` for a lease billed on ``billing_day``.

    A billing day past the end of a short month clamps to that month's last day,
    so a lease billed on the 31st is billed on the 28th in February rather than
    skipping the month entirely.
    """
    if not MIN_BILLING_DAY <= billing_day <= MAX_BILLING_DAY:
        raise UnusableInput(f"billing day out of range: {billing_day}")
    candidate = _day_in_month(day, billing_day)
    if candidate >= day:
        return candidate
    return _day_in_month(add_months(day, 1), billing_day)


def _day_in_month(day: date, billing_day: int) -> date:
    last = calendar.monthrange(day.year, day.month)[1]
    return day.replace(day=min(billing_day, last))


def iter_month_periods(start: date, end: date) -> Iterator[Period]:
    """Yield consecutive periods covering ``start``..``end``, clipped to the ends.

    A range that starts mid-month yields a short first period and a short last
    period, which is exactly the shape a billing run needs.
    """
    if end < start:
        raise UnusableInput(f"range ends before it starts: {start} to {end}")
    cursor = start
    while cursor <= end:
        period = month_period(cursor.year, cursor.month)
        clipped = Period(max(period.start, start), min(period.end, end))
        yield clipped
        cursor = clipped.end + timedelta(days=1)


def thirty_360_days(period: Period) -> int:
    """Day count on the 30/360 convention, counting the end day as exclusive.

    The end is shifted forward one day before counting so a full calendar month
    measures exactly 30 days and a full year exactly 360.
    """
    end_exclusive = period.end + timedelta(days=1)
    start_day = min(period.start.day, DAYS_PER_MONTH_30)
    end_day = min(end_exclusive.day, DAYS_PER_MONTH_30)
    return (
        360 * (end_exclusive.year - period.start.year)
        + DAYS_PER_MONTH_30 * (end_exclusive.month - period.start.month)
        + (end_day - start_day)
    )


def period_fraction(period: Period, basis: ProrationBasis) -> Fraction:
    """The share of a monthly period that ``period`` represents under ``basis``.

    ACTUAL_ACTUAL divides by the length of the month the period starts in, so a
    16-day share of January is 16/31 while the same 16 days in February are
    16/28. ACTUAL_30 divides by a flat 30. THIRTY_360 counts the period on the
    bond convention and divides by 30, so a 15-day share is exactly one half.
    """
    if basis is ProrationBasis.THIRTY_360:
        return Fraction(thirty_360_days(period), DAYS_PER_MONTH_30)
    if basis is ProrationBasis.ACTUAL_30:
        return Fraction(period.days, DAYS_PER_MONTH_30)
    denominator = calendar.monthrange(period.start.year, period.start.month)[1]
    return Fraction(period.days, denominator)


def annual_fraction(period: Period, days_per_year: int = 360) -> Fraction:
    """The share of a year a period represents, for interest and late-fee accrual.

    Kept separate from :func:`period_fraction` because an annual convention and
    a monthly proration cannot share a denominator without one of them lying.
    """
    if days_per_year <= 0:
        raise UnusableInput(f"days per year must be positive: {days_per_year}")
    return Fraction(period.days, days_per_year)


def clamp(day: date, bounds: Period) -> date:
    """Pull a date inside a period; used when a lease ends before a charge does."""
    return min(max(day, bounds.start), bounds.end)


def months_between(start: date, end: date) -> int:
    """Whole months from ``start`` to ``end``, ignoring the day of month."""
    return (end.year - start.year) * 12 + (end.month - start.month)
