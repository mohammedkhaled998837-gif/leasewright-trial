"""Late payment interest: what an overdue invoice has cost the portfolio so far.

A lease usually says interest runs on an unpaid bill after a grace period, at so many basis
points a month. Nothing in the tool charged it or even showed it, so a manager chasing a
three-month-old invoice could not say what the tenant owed beyond the principal. This computes
the charge from the policy the caller supplies and never invents one of its own: no policy, no
fee.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.errors import UnusableInput
from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

OVERDUE_SQL = (
    "SELECT b.number, b.due_date, b.outstanding_cents, l.code AS lease_code, "
    "pt.legal_name AS tenant, p.code AS property_code "
    "FROM aged b "
    "JOIN leases l ON l.id = b.lease_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE b.status IN ('issued', 'part_paid') AND b.outstanding_cents > 0 "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY b.due_date, b.number"
)


@dataclass(frozen=True)
class LateFeeRow:
    invoice_number: str
    lease_code: str
    tenant: str
    property_code: str
    due_date: date
    days_late: int
    months_charged: int
    outstanding_cents: Cents
    fee_cents: Cents


def months_late(days_late: int, *, grace_days: int) -> int:
    """Whole months of interest an invoice has run, after the grace period.

    A month is thirty days and only whole months are charged: a partial month is not billed,
    because a fee that rounds up is a fee nobody can check against the lease.
    """
    chargeable = days_late - grace_days
    if chargeable <= 0:
        return 0
    return chargeable // 30


def late_fee_cents(
    outstanding_cents: Cents, *, days_late: int, percent_bp: int, grace_days: int
) -> Cents:
    """The interest on one invoice: the monthly rate applied to whole months late.

    Rounded down, so the fee never claims a cent the lease does not support.
    """
    if outstanding_cents < 0:
        raise UnusableInput("interest runs on money owed, not on a credit", field="outstanding")
    if percent_bp < 0:
        raise UnusableInput("an interest rate must not be negative", field="percent_bp")
    months = months_late(days_late, grace_days=grace_days)
    return outstanding_cents * percent_bp * months // 10_000


class LateFeeService(AuditedComponent):
    """One query over the open invoices; the interest is arithmetic on the rows."""

    def fees(
        self,
        *,
        as_of: date,
        percent_bp: int,
        grace_days: int = 0,
        property_code: str | None = None,
    ) -> list[LateFeeRow]:
        if grace_days < 0:
            raise UnusableInput("a grace period must not be negative", field="grace_days")
        rows = movements(self._database, OVERDUE_SQL, (property_code, property_code), through=as_of)
        found: list[LateFeeRow] = []
        for row in rows:
            due = date.fromisoformat(row["due_date"])
            days_late = max((as_of - due).days, 0)
            outstanding = int(row["outstanding_cents"])
            found.append(
                LateFeeRow(
                    invoice_number=row["number"],
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    due_date=due,
                    days_late=days_late,
                    months_charged=months_late(days_late, grace_days=grace_days),
                    outstanding_cents=outstanding,
                    fee_cents=late_fee_cents(
                        outstanding,
                        days_late=days_late,
                        percent_bp=percent_bp,
                        grace_days=grace_days,
                    ),
                )
            )
        return found


@dataclass(frozen=True)
class LateFeeBand:
    """One band of lateness: how many invoices sit in it and what interest they carry."""

    band: str
    invoices: int
    fee_cents: Cents


BANDS = ((30, "inside 30 days"), (60, "31 to 60 days"), (90, "61 to 90 days"))


def band_for(days_late: int) -> str:
    """Which band an invoice's lateness falls in, the freshest money first."""
    for limit, label in BANDS:
        if days_late <= limit:
            return label
    return "over 90 days"


def by_band(rows: list[LateFeeRow]) -> list[LateFeeBand]:
    """The interest banded by how late the invoice is, the freshest band first."""
    grouped: dict[str, list[LateFeeRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.days_late), []).append(row)
    order = [label for _, label in BANDS] + ["over 90 days"]
    return [
        LateFeeBand(
            band=band,
            invoices=len(grouped[band]),
            fee_cents=sum(item.fee_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]
