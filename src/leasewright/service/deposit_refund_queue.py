"""Leases that have ended with the tenant's deposit still in hand.

A deposit is owed back when the term ends, less whatever was deducted for damage or arrears, and the
refund is the step everybody forgets: the lease closes, the unit is re-let, and the tenant's money
sits in the account until they ask. This lists the ended leases whose deposit ledger still holds a
balance, with how long since the term ended, so the refund is a queue and not a memory.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.store.deposits import DepositStore
from leasewright.wiring import AuditedComponent

ENDED_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.status, l.start_date, "
    "l.last_day AS end_date, "
    "l.terminated_on, pt.legal_name AS tenant, p.code AS property_code "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.last_day <= ? AND (? IS NULL OR p.code = ?) "
    "ORDER BY l.code"
)

STALE_DAYS = 30


@dataclass(frozen=True)
class RefundQueueRow:
    """One ended lease: what is still held, and how long since the term closed."""

    lease_code: str
    tenant: str
    property_code: str
    status: str
    ended_on: date
    held_cents: Cents
    deducted_cents: Cents
    days_since_end: int

    @property
    def is_overdue(self) -> bool:
        """A deposit held a month past the term end is the tenant's next phone call."""
        return self.days_since_end >= STALE_DAYS


class DepositRefundQueueService(AuditedComponent):
    """The ended leases read against the deposit ledger they left behind."""

    def queue(self, *, as_of: date, property_code: str | None = None) -> list[RefundQueueRow]:
        """Every ended lease still holding the tenant's money, longest wait first."""
        deposits = DepositStore(self._database, self._audit)
        found: list[RefundQueueRow] = []
        for row in self._database.query(
            ENDED_SQL, (as_of.isoformat(), property_code, property_code)
        ):
            ledger = deposits.ledger(int(row["lease_id"]), as_of=as_of)
            balance = ledger.balance_cents
            if balance <= 0:
                continue
            ended_on = row["terminated_on"] or row["end_date"]
            if ended_on is None:
                continue
            ended = date.fromisoformat(ended_on)
            found.append(
                RefundQueueRow(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    status=row["status"],
                    ended_on=ended,
                    held_cents=balance,
                    deducted_cents=ledger.deducted_cents,
                    days_since_end=max((as_of - ended).days, 0),
                )
            )
        return sorted(found, key=lambda item: (-item.days_since_end, item.lease_code))

    def totals(self, rows: list[RefundQueueRow]) -> tuple[Cents, int]:
        """What the ended leases still hold, and how many of them have waited past a month."""
        return (
            sum(row.held_cents for row in rows),
            sum(1 for row in rows if row.is_overdue),
        )


MONTHS_IN_YEAR = 12
AGE_BUCKETS = ((30, "0-30"), (90, "31-90"), (180, "91-180"), (None, "181+"))


def age_bucket(days_since_end: int) -> str:
    """Which band of waiting time a held deposit sits in, longest band last."""
    for limit, label in AGE_BUCKETS:
        if limit is None or days_since_end <= limit:
            return label
    return "181+"


@dataclass(frozen=True)
class RefundBand:
    """One band of waiting: how many refunds sit in it and what is held for them."""

    band: str
    refunds: int
    held_cents: Cents


WAIT_BANDS = ((0, "inside a week"), (30, "inside a month"), (90, "inside a quarter"))


def band_for(days_since_end: int) -> str:
    """Which band a waiting refund falls in, the shortest wait first."""
    for limit, label in WAIT_BANDS:
        if days_since_end <= limit:
            return label
    return "over a quarter"


def by_band(rows: list[RefundQueueRow]) -> list[RefundBand]:
    """The refunds banded by how long the tenant has waited, the shortest wait first."""
    grouped: dict[str, list[RefundQueueRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.days_since_end), []).append(row)
    order = [label for _, label in WAIT_BANDS] + ["over a quarter"]
    return [
        RefundBand(
            band=band,
            refunds=len(grouped[band]),
            held_cents=sum(item.held_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class RefundAge:
    """One band of waiting times: how many leases sit in it and what they still hold."""

    bucket: str
    leases: int
    held_cents: Cents


def by_age(rows: list[RefundQueueRow]) -> list[RefundAge]:
    """The held deposits banded by how long the tenant has waited, longest band last."""
    order = {label: position for position, (_, label) in enumerate(AGE_BUCKETS)}
    grouped: dict[str, list[RefundQueueRow]] = {}
    for row in rows:
        grouped.setdefault(age_bucket(row.days_since_end), []).append(row)
    found = [
        RefundAge(
            bucket=bucket,
            leases=len(lines),
            held_cents=sum(line.held_cents for line in lines),
        )
        for bucket, lines in grouped.items()
    ]
    return sorted(found, key=lambda item: order.get(item.bucket, len(order)))


@dataclass(frozen=True)
class PropertyRefunds:
    """One property's ended leases: how many still hold a deposit and how much is owed back."""

    property_code: str
    leases: int
    held_cents: Cents
    deducted_cents: Cents
    longest_days_since_end: int


def by_property(rows: list[RefundQueueRow]) -> list[PropertyRefunds]:
    """The refunds per property, the one holding the money longest first."""
    grouped: dict[str, list[RefundQueueRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyRefunds(
                property_code=property_code,
                leases=len(lines),
                held_cents=sum(line.held_cents for line in lines),
                deducted_cents=sum(line.deducted_cents for line in lines),
                longest_days_since_end=max(line.days_since_end for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.held_cents, item.property_code),
    )


@dataclass(frozen=True)
class TenantRefunds:
    """One tenant's ended leases: how many still hold a deposit and what is owed back."""

    tenant: str
    leases: int
    held_cents: Cents
    longest_days_since_end: int


def by_tenant(rows: list[RefundQueueRow]) -> list[TenantRefunds]:
    """The refunds per tenant, the largest holding first, which is who to pay first."""
    grouped: dict[str, list[RefundQueueRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantRefunds(
                tenant=tenant,
                leases=len(lines),
                held_cents=sum(line.held_cents for line in lines),
                longest_days_since_end=max(line.days_since_end for line in lines),
            )
            for tenant, lines in grouped.items()
        ),
        key=lambda item: (-item.held_cents, item.tenant),
    )


@dataclass(frozen=True)
class PeriodRefunds:
    """One period of term ends: how many leases still hold a deposit and what is owed back."""

    period: str
    leases: int
    held_cents: Cents


def _period_of(day: date, months_per_period: int) -> str:
    if months_per_period == 1:
        return day.strftime("%Y-%m")
    if months_per_period == MONTHS_IN_YEAR:
        return str(day.year)
    quarter = (day.month - 1) // months_per_period + 1
    return f"{day.year}-Q{quarter}"


def by_period(rows: list[RefundQueueRow], *, months_per_period: int) -> list[PeriodRefunds]:
    """The refunds banded by the period the term ended in, earliest first, oldest cohort leading."""
    grouped: dict[str, list[RefundQueueRow]] = {}
    for row in rows:
        grouped.setdefault(_period_of(row.ended_on, months_per_period), []).append(row)
    return sorted(
        (
            PeriodRefunds(
                period=period,
                leases=len(lines),
                held_cents=sum(line.held_cents for line in lines),
            )
            for period, lines in grouped.items()
        ),
        key=lambda item: item.period,
    )
