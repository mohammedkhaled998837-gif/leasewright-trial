"""Deposits returned while the lease still owed money.

The tool allows a refund with bills open, because a tenant may settle separately. What it does not
do is say so afterwards: the deposit liability falls and the arrears stay, and nobody can see that
the security went back before the debt did.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

REFUND_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, pt.legal_name AS tenant, "
    "max(dm.occurred_on) AS refunded_on, sum(dm.amount_cents) AS refunded_cents, "
    "COALESCE((SELECT sum(ib.outstanding_cents) FROM balances ib "
    "WHERE ib.lease_id = l.id), 0) AS outstanding_cents "
    "FROM deposit_movements dm JOIN leases l ON l.id = dm.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE dm.kind = 'refund' AND dm.occurred_on <= ? "
    "GROUP BY l.id ORDER BY refunded_on"
)


@dataclass(frozen=True)
class RefundOpenRow:
    """One lease whose deposit went back while a bill was still open."""

    lease_code: str
    property_code: str
    tenant: str
    refunded_on: date
    refunded_cents: Cents
    outstanding_cents: Cents

    @property
    def is_open(self) -> bool:
        return self.outstanding_cents > 0


@dataclass(frozen=True)
class RefundOpenTotal:
    """How many leases refunded, how many still owed, and what is outstanding after the refund."""

    leases: int
    open: int
    outstanding_cents: Cents


class RefundOpenBillsService(AuditedComponent):
    """One query over the refunds and the balances they left behind."""

    def rows(self, *, as_of: date) -> tuple[list[RefundOpenRow], RefundOpenTotal]:
        found = movements(self._database, REFUND_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            RefundOpenRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                tenant=str(row["tenant"]),
                refunded_on=date.fromisoformat(str(row["refunded_on"])),
                refunded_cents=int(row["refunded_cents"]),
                outstanding_cents=int(row["outstanding_cents"]),
            )
            for row in found
        ]
        total = RefundOpenTotal(
            leases=len(rows),
            open=sum(1 for row in rows if row.is_open),
            outstanding_cents=sum(row.outstanding_cents for row in rows if row.is_open),
        )
        return sorted(rows, key=lambda row: (-row.outstanding_cents, row.lease_code)), total
