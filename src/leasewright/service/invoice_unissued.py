"""Drafts that were built and never issued.

A draft is a bill the office prepared and has not sent. One left sitting is a tenant who was never
asked for the money, and the ageing reports do not see it because ageing starts at issue.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

UNISSUED_SQL = (
    "SELECT i.number, i.period_start, i.period_end, i.total_cents, l.code AS lease_code, "
    "p.code AS property_code "
    "FROM documents i JOIN leases l ON l.id = i.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE i.status = 'draft' AND i.period_end <= ? "
    "ORDER BY i.period_start, i.number"
)


@dataclass(frozen=True)
class UnissuedInvoiceRow:
    """One draft that has been waiting since the period it covers."""

    number: str
    lease_code: str
    property_code: str
    period_start: date
    period_end: date
    total_cents: Cents

    def days_waiting(self, as_of: date) -> int:
        """How long the bill has sat unissued since the period it covers ended."""
        return max((as_of - self.period_end).days, 0)


@dataclass(frozen=True)
class UnissuedInvoiceTotal:
    """How many drafts are waiting, what they are worth and how long the oldest has sat."""

    drafts: int
    total_cents: Cents
    oldest_days: int


class UnissuedInvoiceService(AuditedComponent):
    """One query over the drafts and the periods they cover."""

    def rows(self, *, as_of: date) -> tuple[list[UnissuedInvoiceRow], UnissuedInvoiceTotal]:
        found = movements(self._database, UNISSUED_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            UnissuedInvoiceRow(
                number=str(row["number"]),
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                period_start=date.fromisoformat(str(row["period_start"])),
                period_end=date.fromisoformat(str(row["period_end"])),
                total_cents=int(row["total_cents"]),
            )
            for row in found
        ]
        total = UnissuedInvoiceTotal(
            drafts=len(rows),
            total_cents=sum(row.total_cents for row in rows),
            oldest_days=max((row.days_waiting(as_of) for row in rows), default=0),
        )
        return sorted(rows, key=lambda row: (-row.days_waiting(as_of), row.number)), total
