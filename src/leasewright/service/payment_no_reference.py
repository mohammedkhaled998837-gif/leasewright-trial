"""Payments recorded without a reference.

A reference is what ties a payment row to a line on a bank statement. A payment without one can be
matched to nothing, so a question about it months later is answered from memory.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

REFERENCE_SQL = (
    "SELECT p.id, p.received_on, p.amount_cents, p.method, l.code AS lease_code, "
    "p.reference, p.reversed_on "
    "FROM payments p JOIN leases l ON l.id = p.lease_id "
    "WHERE (p.reversed_on IS NULL OR substr(p.reversed_on,1,10)>(SELECT day FROM cutoff)) "
    "AND p.received_on <= ? "
    "AND (p.reference IS NULL OR trim(p.reference) = '') "
    "ORDER BY p.received_on DESC, p.id DESC"
)


@dataclass(frozen=True)
class NoReferenceRow:
    """One payment that carries no reference to match against a statement."""

    payment_id: int
    lease_code: str
    received_on: date
    method: str
    amount_cents: Cents


@dataclass(frozen=True)
class NoReferenceTotal:
    """How many payments carry no reference and what they add to."""

    payments: int
    amount_cents: Cents


class PaymentNoReferenceService(AuditedComponent):
    """One query over the payments and the reference they should carry."""

    def rows(self, *, as_of: date) -> tuple[list[NoReferenceRow], NoReferenceTotal]:
        found = movements(self._database, REFERENCE_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            NoReferenceRow(
                payment_id=int(row["id"]),
                lease_code=str(row["lease_code"]),
                received_on=date.fromisoformat(str(row["received_on"])),
                method=str(row["method"]),
                amount_cents=int(row["amount_cents"]),
            )
            for row in found
        ]
        total = NoReferenceTotal(
            payments=len(rows),
            amount_cents=sum(row.amount_cents for row in rows),
        )
        return rows, total
