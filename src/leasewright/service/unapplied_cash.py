"""Money received and never allocated to an invoice.

An unapplied payment is cash the portfolio holds and has not put against a bill, so
the tenant still looks overdue and the ledger still shows arrears that the bank
says are settled. This report is the queue that clears it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.db.connection import Database
from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

UNAPPLIED_BY_PROPERTY_SQL = (
    "SELECT p.code AS property_code, pay.received_on, c.unapplied_cents "
    "FROM payments pay JOIN cash c ON c.payment_id=pay.id "
    "JOIN leases l ON l.id = pay.lease_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE c.unapplied_cents > 0 "
    "ORDER BY pay.received_on, pay.id"
)

UNAPPLIED_SQL = (
    "SELECT pay.id, pay.received_on, pay.method, pay.reference, pay.amount_cents, "
    "c.unapplied_cents, l.code AS lease_code, pt.legal_name AS tenant "
    "FROM payments pay JOIN cash c ON c.payment_id=pay.id "
    "JOIN leases l ON l.id = pay.lease_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE c.unapplied_cents > 0 "
    "ORDER BY pay.received_on, pay.id"
)


@dataclass(frozen=True)
class UnappliedRow:
    payment_id: int
    received_on: date
    lease_code: str
    tenant: str
    method: str
    reference: str | None
    amount_cents: Cents
    unapplied_cents: Cents
    age_days: int


@dataclass(frozen=True)
class LeaseUnapplied:
    """One lease's unapplied cash: how much is sitting there and how old the oldest is."""

    lease_code: str
    tenant: str
    payments: int
    unapplied_cents: Cents
    oldest_days: int

    @property
    def needs_chasing(self) -> bool:
        """Cash nobody has applied for a month is the one that turns into a refund argument."""
        return self.oldest_days >= STALE_DAYS


STALE_DAYS = 30


MONTHS_IN_YEAR = 12


class UnappliedCashService(AuditedComponent):
    """One query; the age is measured from the day the cash arrived."""

    def unapplied(self, *, as_of: date, min_age_days: int = 0) -> list[UnappliedRow]:
        rows = movements(self._database, UNAPPLIED_SQL, through=as_of)
        return [
            UnappliedRow(
                payment_id=int(row["id"]),
                received_on=date.fromisoformat(row["received_on"]),
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                method=row["method"],
                reference=row["reference"],
                amount_cents=int(row["amount_cents"]),
                unapplied_cents=int(row["unapplied_cents"]),
                age_days=max((as_of - date.fromisoformat(row["received_on"])).days, 0),
            )
            for row in rows
            if (as_of - date.fromisoformat(row["received_on"])).days >= min_age_days
        ]

    def by_property(self, *, as_of: date, min_age_days: int = 0) -> list[PropertyUnapplied]:
        """The unapplied cash per property, most money first, so the chase starts where it sits."""
        return _property_rows(self._database, as_of, min_age_days)

    def by_lease(self, rows: list[UnappliedRow]) -> list[LeaseUnapplied]:
        """The same cash grouped by the lease it arrived against, oldest first.

        A worklist row is one payment; the question the office actually asks is which tenant has
        money sitting here, because one call settles every payment on that lease at once.
        """
        grouped: dict[str, list[UnappliedRow]] = {}
        for row in rows:
            grouped.setdefault(row.lease_code, []).append(row)
        found = [
            LeaseUnapplied(
                lease_code=lease_code,
                tenant=lines[0].tenant,
                payments=len(lines),
                unapplied_cents=sum(line.unapplied_cents for line in lines),
                oldest_days=max(line.age_days for line in lines),
            )
            for lease_code, lines in grouped.items()
        ]
        return sorted(found, key=lambda row: (-row.unapplied_cents, row.lease_code))

    def by_lease_totals(self, rows: list[LeaseUnapplied]) -> tuple[int, Cents, int]:
        """How many leases, what they hold between them, and how many have gone stale."""
        return (
            len(rows),
            sum(row.unapplied_cents for row in rows),
            sum(1 for row in rows if row.needs_chasing),
        )


@dataclass(frozen=True)
class PropertyUnapplied:
    """One property's cash sitting unapplied: how many payments and how long the oldest has sat."""

    property_code: str
    payments: int
    unapplied_cents: Cents
    oldest_days: int


def _property_rows(database: Database, as_of: date, min_age_days: int) -> list[PropertyUnapplied]:
    rows = movements(database, UNAPPLIED_BY_PROPERTY_SQL, through=as_of)
    grouped: dict[str, list[tuple[int, int]]] = {}
    for row in rows:
        age = max((as_of - date.fromisoformat(row["received_on"])).days, 0)
        if age < min_age_days:
            continue
        grouped.setdefault(row["property_code"], []).append((age, int(row["unapplied_cents"])))
    return sorted(
        (
            PropertyUnapplied(
                property_code=property_code,
                payments=len(lines),
                unapplied_cents=sum(line[1] for line in lines),
                oldest_days=max(line[0] for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.unapplied_cents, item.property_code),
    )


@dataclass(frozen=True)
class MethodUnapplied:
    """One payment method's unapplied cash: how many payments and how long the oldest has sat."""

    method: str
    payments: int
    unapplied_cents: Cents
    oldest_days: int


def by_method(rows: list[UnappliedRow]) -> list[MethodUnapplied]:
    """The unapplied cash per method, most money first, so the cause is visible in the mix."""
    grouped: dict[str, list[UnappliedRow]] = {}
    for row in rows:
        grouped.setdefault(row.method, []).append(row)
    return sorted(
        (
            MethodUnapplied(
                method=method,
                payments=len(lines),
                unapplied_cents=sum(line.unapplied_cents for line in lines),
                oldest_days=max(line.age_days for line in lines),
            )
            for method, lines in grouped.items()
        ),
        key=lambda item: (-item.unapplied_cents, item.method),
    )


@dataclass(frozen=True)
class PeriodUnapplied:
    """One calendar period's unapplied cash: how many payments and how long the oldest has sat."""

    period: str
    payments: int
    unapplied_cents: Cents
    oldest_days: int


def _period_of(day: date, months_per_period: int) -> str:
    if months_per_period == MONTHS_IN_YEAR:
        return str(day.year)
    quarter = (day.month - 1) // months_per_period + 1
    return f"{day.year}-Q{quarter}"


def by_period(rows: list[UnappliedRow], *, months_per_period: int) -> list[PeriodUnapplied]:
    """The unapplied cash per quarter or year, earliest first, so an old period is not lost."""
    grouped: dict[str, list[UnappliedRow]] = {}
    for row in rows:
        grouped.setdefault(_period_of(row.received_on, months_per_period), []).append(row)
    return sorted(
        (
            PeriodUnapplied(
                period=period,
                payments=len(lines),
                unapplied_cents=sum(line.unapplied_cents for line in lines),
                oldest_days=max(line.age_days for line in lines),
            )
            for period, lines in grouped.items()
        ),
        key=lambda item: item.period,
    )


@dataclass(frozen=True)
class UnappliedBand:
    """One band of how long cash has sat unapplied: how many receipts and what is waiting."""

    band: str
    receipts: int
    unapplied_cents: Cents


BANDS = ((30, "inside a month"), (90, "inside a quarter"), (180, "inside half a year"))


def band_for(age_days: int) -> str:
    """Which band an unapplied receipt falls in, the freshest first."""
    for limit, label in BANDS:
        if age_days <= limit:
            return label
    return "over half a year"


def by_band(rows: list[UnappliedRow]) -> list[UnappliedBand]:
    """The unapplied cash banded by how long it has waited, the freshest first."""
    grouped: dict[str, list[UnappliedRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.age_days), []).append(row)
    order = [label for _, label in BANDS] + ["over half a year"]
    return [
        UnappliedBand(
            band=band,
            receipts=len(grouped[band]),
            unapplied_cents=sum(item.unapplied_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class UnappliedTenant:
    """One tenant's unapplied cash: how many receipts wait and the oldest wait among them."""

    tenant: str
    receipts: int
    unapplied_cents: Cents
    oldest_days: int


def by_tenant(rows: list[UnappliedRow]) -> list[UnappliedTenant]:
    """The unapplied cash added up per tenant, the longest waiting tenant first."""
    grouped: dict[str, list[UnappliedRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            UnappliedTenant(
                tenant=tenant,
                receipts=len(items),
                unapplied_cents=sum(item.unapplied_cents for item in items),
                oldest_days=max(item.age_days for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (-item.unapplied_cents, item.tenant),
    )
