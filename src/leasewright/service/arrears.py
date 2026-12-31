"""Arrears per lease: what one tenant owes, how late it is, and when they last paid.

The aging report cuts by invoice, which is what a filing needs. A collections call
needs the other cut: one line per lease, the total owed, how late the oldest unpaid
invoice is, and whether the tenant has paid anything recently.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.service.reports import AGING_BUCKETS, bucket_for
from leasewright.wiring import AuditedComponent

OPEN_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "count(DISTINCT b.invoice_id) AS open_invoices, min(b.due_date) AS oldest_due, "
    "sum(b.outstanding_cents) AS outstanding "
    "FROM aged b "
    "JOIN leases l ON l.id = b.lease_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE b.status IN ('issued', 'part_paid') AND b.outstanding_cents > 0 "
    "AND (? IS NULL OR p.code = ?) "
    "GROUP BY l.code, pt.legal_name, p.code ORDER BY l.code"
)

BUCKET_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "b.due_date, b.outstanding_cents "
    "FROM aged b "
    "JOIN leases l ON l.id = b.lease_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE b.status IN ('issued', 'part_paid') AND b.outstanding_cents > 0 "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY l.code, b.due_date"
)

LAST_PAYMENT_SQL = (
    "SELECT l.code AS lease_code, max(pay.received_on) AS last_paid "
    "FROM payments pay JOIN leases l ON l.id = pay.lease_id "
    "WHERE pay.received_on <= (SELECT day FROM cutoff) "
    "AND (pay.reversed_on IS NULL OR substr(pay.reversed_on,1,10)>(SELECT day FROM cutoff)) "
    "GROUP BY l.code"
)


@dataclass(frozen=True)
class ArrearsRow:
    lease_code: str
    tenant: str
    property_code: str
    open_invoices: int
    oldest_due: date
    days_late: int
    outstanding_cents: Cents
    last_paid_on: date | None


class ArrearsService(AuditedComponent):
    """Two queries: the open invoices per lease, and the last payment per lease."""

    def by_lease(
        self, *, as_of: date, property_code: str | None = None, min_days_late: int = 0
    ) -> list[ArrearsRow]:
        """Every lease with money outstanding, oldest arrears first."""
        last_paid = {
            row["lease_code"]: date.fromisoformat(row["last_paid"])
            for row in movements(self._database, LAST_PAYMENT_SQL, through=as_of)
            if row["last_paid"]
        }
        rows = movements(self._database, OPEN_SQL, (property_code, property_code), through=as_of)
        result = [
            ArrearsRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                open_invoices=int(row["open_invoices"]),
                oldest_due=date.fromisoformat(row["oldest_due"]),
                days_late=max((as_of - date.fromisoformat(row["oldest_due"])).days, 0),
                outstanding_cents=int(row["outstanding"]),
                last_paid_on=last_paid.get(row["lease_code"]),
            )
            for row in rows
        ]
        kept = [row for row in result if row.days_late >= min_days_late]
        return sorted(kept, key=lambda item: (-item.days_late, item.lease_code))


@dataclass(frozen=True)
class ArrearsBucket:
    """One bucket of the arrears ladder: how many leases owe in it and how much."""

    bucket: str
    leases: int
    outstanding_cents: Cents


@dataclass(frozen=True)
class ArrearsAgingRow:
    """One lease's arrears spread across the ageing buckets, so the oldest money is visible."""

    lease_code: str
    tenant: str
    property_code: str
    amounts: tuple[Cents, ...]

    @property
    def total_cents(self) -> Cents:
        return sum(self.amounts)

    def amount_in(self, position: int) -> Cents:
        """The money in one bucket, by its position in the ageing, zero when the lease has none."""
        return self.amounts[position] if position < len(self.amounts) else 0


class ArrearsAgingService(AuditedComponent):
    """The same arrears as the lease view, cut by how late each invoice is."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[ArrearsAgingRow]:
        """Every lease with money outstanding, one line per lease, oldest bucket last."""
        labels = [label for _, label in AGING_BUCKETS]
        position = {label: index for index, label in enumerate(labels)}
        grouped: dict[str, list[Cents]] = {}
        named: dict[str, tuple[str, str]] = {}
        for row in movements(
            self._database, BUCKET_SQL, (property_code, property_code), through=as_of
        ):
            days_late = max((as_of - date.fromisoformat(row["due_date"])).days, 0)
            slot = position[bucket_for(days_late)]
            amounts = grouped.setdefault(row["lease_code"], [0] * len(labels))
            amounts[slot] += int(row["outstanding_cents"])
            named[row["lease_code"]] = (row["tenant"], row["property_code"])
        found = [
            ArrearsAgingRow(
                lease_code=lease_code,
                tenant=named[lease_code][0],
                property_code=named[lease_code][1],
                amounts=tuple(amounts),
            )
            for lease_code, amounts in grouped.items()
        ]
        return sorted(found, key=lambda row: (-row.amount_in(len(labels) - 1), row.lease_code))

    def bucket_rows(self, rows: list[ArrearsAgingRow]) -> list[ArrearsBucket]:
        """Each bucket as its own row: how many leases sit in it and what they owe there."""
        labels = [label for _, label in AGING_BUCKETS]
        return [
            ArrearsBucket(
                bucket=label,
                leases=sum(1 for row in rows if row.amount_in(position) > 0),
                outstanding_cents=sum(row.amount_in(position) for row in rows),
            )
            for position, label in enumerate(labels)
        ]

    def bucket_totals(self, rows: list[ArrearsAgingRow]) -> list[tuple[str, Cents]]:
        """Each bucket across every lease, so the footer cannot disagree with the rows."""
        labels = [label for _, label in AGING_BUCKETS]
        return [
            (label, sum(row.amount_in(position) for row in rows))
            for position, label in enumerate(labels)
        ]


def total_outstanding(rows: list[ArrearsRow]) -> Cents:
    """The arrears the rows add up to, so a footer cannot disagree with them."""
    return sum(row.outstanding_cents for row in rows)


@dataclass(frozen=True)
class ArrearsBand:
    """One band of lateness: how many leases sit in it and what they owe."""

    band: str
    leases: int
    outstanding_cents: Cents


BANDS = ((30, "inside 30 days"), (60, "31 to 60 days"), (90, "61 to 90 days"))


def band_for(days_late: int) -> str:
    """Which band a lease's lateness falls in, the freshest money first."""
    for limit, label in BANDS:
        if days_late <= limit:
            return label
    return "over 90 days"


def by_band(rows: list[ArrearsRow]) -> list[ArrearsBand]:
    """The arrears banded by how late the money is, the freshest band first."""
    grouped: dict[str, list[ArrearsRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.days_late), []).append(row)
    order = [label for _, label in BANDS] + ["over 90 days"]
    return [
        ArrearsBand(
            band=band,
            leases=len(grouped[band]),
            outstanding_cents=sum(item.outstanding_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]
