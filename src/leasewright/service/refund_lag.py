"""How long a tenant waits for the deposit, which is what a refund policy is judged on.

The refund queue says what is still held and how long since the term closed. It cannot say how long
the refunds that were paid took, and that is the number a tenant complains about. This measures the
days between the end of the tenancy and the day the refund left, so the office can see whether the
money goes back when the policy says it should.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

LAG_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "COALESCE(l.terminated_on, l.end_date) AS ended_on, d.occurred_on AS refunded_on, "
    "d.amount_cents "
    "FROM deposit_movements d JOIN leases l ON l.id = d.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE d.kind = 'refund' AND d.occurred_on BETWEEN ? AND ? "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY d.occurred_on, l.code"
)


@dataclass(frozen=True)
class LagRow:
    """One refund: the days between the tenancy ending and the money going back."""

    lease_code: str
    tenant: str
    property_code: str
    ended_on: date
    refunded_on: date
    amount_cents: int

    @property
    def days(self) -> int:
        return (self.refunded_on - self.ended_on).days


@dataclass(frozen=True)
class LagTotal:
    """The refunds paid in the window and how long they took."""

    refunds: int
    days: int
    worst_days: int

    @property
    def average_days(self) -> float:
        if self.refunds <= 0:
            return 0.0
        return round(self.days / self.refunds, 1)


class RefundLagService(AuditedComponent):
    """One query over the refunds paid in a window."""

    def rows(
        self, *, start: date, end: date, property_code: str | None = None
    ) -> tuple[list[LagRow], LagTotal]:
        found = self._database.query(
            LAG_SQL, (start.isoformat(), end.isoformat(), property_code, property_code)
        )
        rows = [
            LagRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                ended_on=date.fromisoformat(str(row["ended_on"])),
                refunded_on=date.fromisoformat(str(row["refunded_on"])),
                amount_cents=int(row["amount_cents"]),
            )
            for row in found
            if row["ended_on"] is not None
        ]
        total = LagTotal(
            refunds=len(rows),
            days=sum(row.days for row in rows),
            worst_days=max((row.days for row in rows), default=0),
        )
        return sorted(rows, key=lambda row: (-row.days, row.lease_code)), total
