"""Deposits a tenant is owed back, because the tenancy that held them has ended.

A deposit is the tenant's money held by the landlord, and the day the lease ends it stops being
cover and becomes a liability with a date on it. The deposits report states what is held; nothing
states which of it belongs to a tenancy that has already ended, how long it has been held since,
or how much of the arrears it has to settle first. This walks the ended tenancies and puts the
three numbers on one line, which is the worklist a refund run starts from.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.store.deposits import DepositStore
from leasewright.wiring import AuditedComponent

ENDED_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.status, l.last_day AS "
    "end_date, l.terminated_on, "
    "p.code AS property_code, u.code AS unit_code, pt.legal_name AS tenant "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.last_day <= ? AND (? IS NULL OR p.code = ?) "
    "ORDER BY COALESCE(l.terminated_on, l.end_date), l.code"
)

ARREARS_SQL = (
    "SELECT COALESCE(sum(b.outstanding_cents), 0) AS outstanding FROM balances b "
    "JOIN leases l ON l.id = b.lease_id "
    "WHERE l.code = ? AND b.status IN ('issued', 'part_paid')"
)


@dataclass(frozen=True)
class DepositReturnRow:
    """One ended tenancy: what is still held, what is owed to it, and how long it has waited."""

    lease_code: str
    tenant: str
    property_code: str
    unit_code: str
    ended_on: date
    days_since_end: int
    held_cents: Cents
    outstanding_cents: Cents

    @property
    def refundable_cents(self) -> Cents:
        """What can go back once the arrears are taken out of what is held."""
        return max(self.held_cents - self.outstanding_cents, 0)

    @property
    def is_overdue(self) -> bool:
        """A refund a month after the tenancy ended is a refund somebody is waiting for."""
        return self.days_since_end >= OVERDUE_DAYS


@dataclass(frozen=True)
class ReturnBand:
    """One band of waiting: how many ended tenancies sit in it and what is refundable."""

    band: str
    leases: int
    refundable_cents: Cents


WAIT_BANDS = ((30, "inside a month"), (90, "inside a quarter"), (180, "inside half a year"))


def band_for(days_since_end: int) -> str:
    """Which band a waiting refund falls in, the shortest wait first."""
    for limit, label in WAIT_BANDS:
        if days_since_end <= limit:
            return label
    return "over half a year"


@dataclass(frozen=True)
class DepositReturnProperty:
    """One property's ended tenancies: what is still held and what could go back today."""

    property_code: str
    leases: int
    waiting: int
    held_cents: Cents
    refundable_cents: Cents


OVERDUE_DAYS = 30


class DepositReturnService(AuditedComponent):
    """The ended tenancies, with the ledger and the arrears that decide what goes back."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[DepositReturnRow]:
        deposits = DepositStore(self._database, self._audit)
        found: list[DepositReturnRow] = []
        for lease in self._database.query(
            ENDED_SQL, (as_of.isoformat(), property_code, property_code)
        ):
            held = deposits.ledger(int(lease["lease_id"]), as_of=as_of).balance_cents
            if held <= 0:
                continue
            ended_on = date.fromisoformat(lease["terminated_on"] or lease["end_date"])
            found.append(
                DepositReturnRow(
                    lease_code=lease["lease_code"],
                    tenant=lease["tenant"],
                    property_code=lease["property_code"],
                    unit_code=lease["unit_code"],
                    ended_on=ended_on,
                    days_since_end=(as_of - ended_on).days,
                    held_cents=held,
                    outstanding_cents=int(
                        movements(
                            self._database, ARREARS_SQL, (lease["lease_code"],), through=as_of
                        )[0][0]
                        or 0
                    ),
                )
            )
        return sorted(found, key=lambda row: (-row.days_since_end, row.lease_code))

    def totals(self, rows: list[DepositReturnRow]) -> tuple[Cents, Cents]:
        """What is held for ended tenancies, and what of it could go back today."""
        return (
            sum(row.held_cents for row in rows),
            sum(row.refundable_cents for row in rows),
        )

    def by_property(self, rows: list[DepositReturnRow]) -> list[DepositReturnProperty]:
        """The ended tenancies added up per property, which is who sends the refunds back."""
        grouped: dict[str, list[DepositReturnRow]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            DepositReturnProperty(
                property_code=property_code,
                leases=len(items),
                waiting=sum(1 for item in items if item.is_overdue),
                held_cents=sum(item.held_cents for item in items),
                refundable_cents=sum(item.refundable_cents for item in items),
            )
            for property_code, items in sorted(grouped.items())
        ]


def by_band(rows: list[DepositReturnRow]) -> list[ReturnBand]:
    """The ended tenancies banded by how long the refund has waited, shortest first."""
    grouped: dict[str, list[DepositReturnRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.days_since_end), []).append(row)
    order = [label for _, label in WAIT_BANDS] + ["over half a year"]
    return [
        ReturnBand(
            band=band,
            leases=len(grouped[band]),
            refundable_cents=sum(item.refundable_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class TenantReturn:
    """One tenant's ended tenancies: what is still held and what could go back to it."""

    tenant: str
    tenancies: int
    overdue: int
    held_cents: Cents
    refundable_cents: Cents


def by_tenant(rows: list[DepositReturnRow]) -> list[TenantReturn]:
    """The deposits added up per tenant, the most refundable first."""
    grouped: dict[str, list[DepositReturnRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantReturn(
                tenant=tenant,
                tenancies=len(items),
                overdue=sum(1 for item in items if item.is_overdue),
                held_cents=sum(item.held_cents for item in items),
                refundable_cents=sum(item.refundable_cents for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (-item.refundable_cents, item.tenant),
    )


@dataclass(frozen=True)
class MonthReturn:
    """One month's ended tenancies: what is still held and what could go back."""

    period: str
    tenancies: int
    overdue: int
    held_cents: Cents
    refundable_cents: Cents


def by_month(rows: list[DepositReturnRow]) -> list[MonthReturn]:
    """The held deposits added up per month the tenancy ended in, the oldest month first."""
    grouped: dict[str, list[DepositReturnRow]] = {}
    for row in rows:
        grouped.setdefault(row.ended_on.strftime("%Y-%m"), []).append(row)
    return [
        MonthReturn(
            period=period,
            tenancies=len(items),
            overdue=sum(1 for item in items if item.is_overdue),
            held_cents=sum(item.held_cents for item in items),
            refundable_cents=sum(item.refundable_cents for item in items),
        )
        for period, items in sorted(grouped.items())
    ]
