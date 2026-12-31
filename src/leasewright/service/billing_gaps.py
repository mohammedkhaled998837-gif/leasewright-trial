"""Leases that should have been billed for a period and were not.

A billing run reports what it billed and what it refused; it says nothing about a lease it never
reached, because a lease with no invoice is not an error to the run. The gap is only visible the
other way round: start from the leases that were running and ask which of them has no invoice for
the period. That is the rent the landlord has not asked for, the quietest loss in the ledger.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import month_period
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.start_date, l.end_date, l.status, "
    "pt.legal_name AS tenant, p.code AS property_code "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)

INVOICE_SQL = (
    "SELECT i.lease_id, i.status FROM documents i WHERE i.period_start BETWEEN ? AND ? "
    "AND i.status != 'void' AND NOT i.is_percentage AND i.cam_pool_id IS NULL"
)

NO_INVOICE = "no invoice"
DRAFT_ONLY = "draft only"


@dataclass(frozen=True)
class BillingGapRow:
    """One lease with nothing issued for the period, and which kind of gap it is."""

    lease_code: str
    tenant: str
    property_code: str
    period_start: date
    gap: str

    @property
    def is_missing(self) -> bool:
        """No invoice at all is the worse gap: a draft at least says someone meant to bill."""
        return self.gap == NO_INVOICE


class BillingGapService(AuditedComponent):
    """The running leases read against the invoices raised for one period."""

    def rows(self, *, day: date, property_code: str | None = None) -> list[BillingGapRow]:
        """Every running lease with no issued invoice for the month containing ``day``."""
        period = month_period(day.year, day.month)
        raised: dict[int, set[str]] = {}
        for row in movements(
            self._database,
            INVOICE_SQL,
            (period.start.isoformat(), period.end.isoformat()),
            through=day,
        ):
            raised.setdefault(int(row["lease_id"]), set()).add(row["status"])
        found: list[BillingGapRow] = []
        for row in self._database.query(
            RUNNING_SQL, (day.isoformat(), property_code, property_code)
        ):
            statuses = raised.get(int(row["lease_id"]), set())
            if "issued" in statuses or "part_paid" in statuses or "paid" in statuses:
                continue
            found.append(
                BillingGapRow(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    period_start=period.start,
                    gap=DRAFT_ONLY if "draft" in statuses else NO_INVOICE,
                )
            )
        return sorted(found, key=lambda item: (item.gap, item.lease_code))

    def totals(self, rows: list[BillingGapRow]) -> tuple[int, int]:
        """How many leases were not billed, and how many of them have nothing at all."""
        return len(rows), sum(1 for row in rows if row.is_missing)


@dataclass(frozen=True)
class PropertyGaps:
    """One property's month: how many leases should have been billed and how many were not."""

    property_code: str
    leases: int
    missing: int
    draft: int


def by_property(rows: list[BillingGapRow]) -> list[PropertyGaps]:
    """The billing gaps per property, the property with the most leases unbilled first."""
    grouped: dict[str, list[BillingGapRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyGaps(
                property_code=property_code,
                leases=len(lines),
                missing=sum(1 for line in lines if line.is_missing),
                draft=sum(1 for line in lines if not line.is_missing),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.missing, item.property_code),
    )


@dataclass(frozen=True)
class TenantGaps:
    """One tenant's month: how many leases should have been billed and how many were not."""

    tenant: str
    leases: int
    missing: int
    draft: int


def by_tenant(rows: list[BillingGapRow]) -> list[TenantGaps]:
    """The billing gaps per tenant, the tenant with the most leases unbilled first."""
    grouped: dict[str, list[BillingGapRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantGaps(
                tenant=tenant,
                leases=len(lines),
                missing=sum(1 for line in lines if line.is_missing),
                draft=sum(1 for line in lines if not line.is_missing),
            )
            for tenant, lines in grouped.items()
        ),
        key=lambda item: (-item.missing, item.tenant),
    )


@dataclass(frozen=True)
class GapKind:
    """One kind of gap: how many leases sit in it and which property they belong to."""

    gap: str
    leases: int


def by_gap(rows: list[BillingGapRow]) -> list[GapKind]:
    """The month's gaps by kind, the worse kind first, so the repair is scoped before it starts."""
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.gap] = counts.get(row.gap, 0) + 1
    return sorted(
        (GapKind(gap=gap, leases=count) for gap, count in counts.items()),
        key=lambda item: (-item.leases, item.gap),
    )
