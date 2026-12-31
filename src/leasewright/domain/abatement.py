"""Rent abatement: the free-rent months and concessions a lease carries.

An abatement is not a discount on the rent the lease says it earns; it is a
separate credit that reduces what the tenant is asked to pay over a window. The
rent schedule stays intact, so the rent roll still shows the contracted rent and
the concession shows up where an auditor looks for it, on the invoice.

The credit is computed per month chunk against the same proration basis the rent
itself used, so a half month of free rent on a 31-day month is 16/31 of the
month's rent, not half of it.
"""

from __future__ import annotations

from datetime import date

from leasewright.calendar_math import Period, ProrationBasis, period_fraction
from leasewright.domain.billing import BillingLine
from leasewright.models.lease import Abatement
from leasewright.money import Cents, RoundingMode, apply_ratio

ABATEMENT_SOURCE = "abatement"


def _overlap(line: Period, window_start: date, window_end: date) -> Period | None:
    start = max(line.start, window_start)
    end = min(line.end, window_end)
    if end < start:
        return None
    return Period(start, end)


def abatement_lines(
    *,
    rent: list[BillingLine],
    abatements: list[Abatement],
    charge_code_id: int,
    basis: ProrationBasis,
    mode: RoundingMode = RoundingMode.HALF_UP,
) -> list[BillingLine]:
    """One credit line per rent line and abatement that overlap.

    Credits carry a negative amount so the invoice's own arithmetic stays a
    single sum. An abatement that covers nothing in the period produces nothing,
    which is what makes it safe to leave an old window on the lease.
    """
    credits: list[BillingLine] = []
    for line in rent:
        chunk_fraction = period_fraction(line.period, basis)
        for abatement in abatements:
            overlap = _overlap(line.period, abatement.start_date, abatement.end_date)
            if overlap is None:
                continue
            share = period_fraction(overlap, basis)
            # Rent is already prorated for the chunk, so the abated part is the
            # overlap's share of that chunk, then the percentage of it.
            abated = apply_ratio(
                line.amount_cents,
                share.numerator * chunk_fraction.denominator * abatement.percent_bp,
                share.denominator * chunk_fraction.numerator * 10_000,
                mode=mode,
            )
            if abated == 0:
                continue
            credits.append(
                BillingLine(
                    charge_code_id=charge_code_id,
                    description=f"Rent abatement: {abatement.reason}",
                    period=overlap,
                    amount_cents=-abated,
                    taxable=line.taxable,
                    source=ABATEMENT_SOURCE,
                )
            )
    return credits


def total_abated(credits: list[BillingLine]) -> Cents:
    """What the credits take off the invoice, as a positive number."""
    return -sum(line.amount_cents for line in credits)
