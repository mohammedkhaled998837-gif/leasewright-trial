"""Cash from one tenant applied to another tenant's bill.

A payment belongs to a lease and so does the invoice it settles. Where the two leases differ the
money of one tenant is paying another's debt, which settles the wrong account and leaves the right
one in arrears.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

CROSS_SQL = (
    "SELECT p.id AS payment_id, pl.code AS paid_on_lease, il_lease.code AS billed_lease, "
    "i.number, p.received_on, pa.amount_cents "
    "FROM matched pa "
    "JOIN payments p ON p.id = pa.payment_id "
    "JOIN leases pl ON pl.id = p.lease_id "
    "JOIN invoices i ON i.id = pa.invoice_id "
    "JOIN leases il_lease ON il_lease.id = i.lease_id "
    "WHERE p.lease_id != i.lease_id AND p.received_on <= ? "
    "ORDER BY p.received_on, i.number"
)


@dataclass(frozen=True)
class CrossLeaseRow:
    """One application where the payment and the bill belong to different leases."""

    payment_id: int
    paid_on_lease: str
    billed_lease: str
    invoice_number: str
    received_on: date
    amount_cents: Cents


@dataclass(frozen=True)
class CrossLeaseTotal:
    """How many applications cross a lease boundary and what they move."""

    applications: int
    amount_cents: Cents


class CashCrossLeaseService(AuditedComponent):
    """One query over the applications, their payments and the bills they settle."""

    def rows(self, *, as_of: date) -> tuple[list[CrossLeaseRow], CrossLeaseTotal]:
        found = movements(self._database, CROSS_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            CrossLeaseRow(
                payment_id=int(row["payment_id"]),
                paid_on_lease=str(row["paid_on_lease"]),
                billed_lease=str(row["billed_lease"]),
                invoice_number=str(row["number"]),
                received_on=date.fromisoformat(str(row["received_on"])),
                amount_cents=int(row["amount_cents"]),
            )
            for row in found
        ]
        total = CrossLeaseTotal(
            applications=len(rows),
            amount_cents=sum(row.amount_cents for row in rows),
        )
        return sorted(rows, key=lambda row: (-row.amount_cents, row.payment_id)), total
