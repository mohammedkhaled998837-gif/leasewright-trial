"""Percentage rent: a retail tenant's share of sales above a breakpoint.

The breakpoint is annual, so the calculation is cumulative over a lease year and
the invoice each month carries the *difference* between what the year's sales now
imply and what has already been billed. Recomputing the whole year every time is
what makes a correction in month nine fix months one to eight instead of leaving
the error in place.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from leasewright.calendar_math import Period, add_months, month_period
from leasewright.constants import BASIS_POINTS, MONTHS_PER_YEAR
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.money import Cents, apply_rate


@dataclass(frozen=True)
class Term:
    lease_id: int
    breakpoint_cents: Cents
    rate_bp: int
    lease_year_start_month: int

    def __post_init__(self) -> None:
        if self.breakpoint_cents < 0:
            raise UnusableInput("a breakpoint cannot be negative", field="breakpoint_cents")
        if not 0 <= self.rate_bp <= BASIS_POINTS:
            raise UnusableInput("a percentage rent rate must be between 0 and 10000 basis points")
        if not 1 <= self.lease_year_start_month <= MONTHS_PER_YEAR:
            raise UnusableInput("the lease year must start in a real month")


@dataclass(frozen=True)
class SalesReport:
    lease_id: int
    period: Period
    gross_sales_cents: Cents

    def __post_init__(self) -> None:
        if self.gross_sales_cents < 0:
            raise UnusableInput("reported sales cannot be negative", field="gross_sales_cents")


@dataclass(frozen=True)
class Assessment:
    lease_year: Period
    cumulative_sales_cents: Cents
    computed_cents: Cents
    already_billed_cents: Cents
    adjustment_cents: Cents

    @property
    def is_credit(self) -> bool:
        """True when the tenant was billed more than the year's sales now imply."""
        return self.adjustment_cents < 0


def lease_year_for(day: date, start_month: int) -> Period:
    """The lease year that contains ``day``, given the month the year starts in."""
    start_this_year = date(day.year, start_month, 1)
    start = (
        start_this_year if day >= start_this_year else add_months(start_this_year, -MONTHS_PER_YEAR)
    )
    end = add_months(start, MONTHS_PER_YEAR) - timedelta(days=1)
    return Period(start, end)


def compute(
    term: Term,
    reports: list[SalesReport],
    *,
    day: date,
    already_billed_cents: Cents,
) -> Assessment:
    """Assess one lease year as at ``day`` and return the adjustment to bill.

    A report outside the lease year is refused rather than ignored: it usually
    means a sales figure was filed against the wrong lease or the wrong period,
    and dropping it would understate the tenant's liability.
    """
    if already_billed_cents < 0:
        raise UnusableInput("already billed percentage rent cannot be negative")
    year = lease_year_for(day, term.lease_year_start_month)
    cumulative = 0
    for report in reports:
        if report.lease_id != term.lease_id:
            raise RuleViolation(
                f"a sales report for lease {report.lease_id} was passed for lease {term.lease_id}",
                lease_id=term.lease_id,
            )
        if not (year.start <= report.period.start and report.period.end <= year.end):
            raise RuleViolation(
                f"the sales report for {report.period.start} to {report.period.end} is outside "
                f"the lease year {year.start} to {year.end}",
                lease_year_start=year.start.isoformat(),
                report_start=report.period.start.isoformat(),
            )
        cumulative += report.gross_sales_cents
    excess = max(cumulative - term.breakpoint_cents, 0)
    computed = apply_rate(excess, Decimal(term.rate_bp) / Decimal(BASIS_POINTS))
    return Assessment(
        lease_year=year,
        cumulative_sales_cents=cumulative,
        computed_cents=computed,
        already_billed_cents=already_billed_cents,
        adjustment_cents=computed - already_billed_cents,
    )


def month_of(day: date) -> Period:
    """The month a sales report covers, for callers that file monthly."""
    return month_period(day.year, day.month)
