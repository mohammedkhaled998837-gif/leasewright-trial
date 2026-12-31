"""The concession a lease grants against the credit its bills carry.

A rent abatement is a term in the file and a credit on the invoice. Where the file grants one and
the bills carry none, the tenant is paying rent the agreement says they do not owe, and the
reverse means a credit nobody agreed to.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

GRANTED_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, "
    "count(ra.id) AS abatements, "
    "COALESCE((SELECT sum(il.amount_cents) FROM invoice_lines il "
    "JOIN documents i ON i.id = il.invoice_id "
    "WHERE i.lease_id = l.id AND il.source = 'abatement' AND i.status != 'void' "
    "AND il.period_end >= ?), 0) AS credit_cents "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN rent_abatements ra ON ra.lease_id = l.id AND ra.start_date <= ? "
    "WHERE (SELECT day FROM cutoff) BETWEEN l.start_date AND l.through_date "
    "GROUP BY l.id ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class AbatementBilledRow:
    """One lease, the concessions it grants and the credit its bills carry."""

    lease_code: str
    property_code: str
    abatements: int
    credit_cents: Cents

    @property
    def is_unbilled(self) -> bool:
        """A concession on the file with no credit on any bill in the window."""
        return self.abatements > 0 and self.credit_cents == 0


@dataclass(frozen=True)
class AbatementBilledTotal:
    """How many leases grant a concession, and how many of those never saw it billed."""

    leases: int
    unbilled: int


class AbatementBilledService(AuditedComponent):
    """One query over the concessions and the credit lines they should produce."""

    def rows(
        self, *, as_of: date, days: int = 365
    ) -> tuple[list[AbatementBilledRow], AbatementBilledTotal]:
        start = as_of - timedelta(days=days - 1)
        found = movements(
            self._database, GRANTED_SQL, (start.isoformat(), as_of.isoformat()), through=as_of
        )
        rows = [
            AbatementBilledRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                abatements=int(row["abatements"]),
                credit_cents=int(row["credit_cents"]),
            )
            for row in found
        ]
        total = AbatementBilledTotal(
            leases=len(rows),
            unbilled=sum(1 for row in rows if row.is_unbilled),
        )
        return sorted(rows, key=lambda row: (not row.is_unbilled, row.lease_code)), total
