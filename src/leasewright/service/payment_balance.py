"""The money a payment states against the money it accounts for.

A payment is one amount in and two places it can be: applied to invoices, or still unapplied. If
the three do not agree, the cash book and the ledger are telling different stories about the same
cheque, and the difference is money nobody can place.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

BALANCE_SQL = (
    "SELECT p.id, p.received_on, p.amount_cents, p.unapplied_cents, p.reference, "
    "l.code AS lease_code, "
    "COALESCE((SELECT sum(pa.amount_cents) FROM payment_applications pa "
    "WHERE pa.payment_id = p.id), 0) AS applied_cents "
    "FROM payments p JOIN leases l ON l.id = p.lease_id "
    "WHERE p.received_on <= ? "
    "ORDER BY p.received_on DESC, p.id DESC"
)


@dataclass(frozen=True)
class PaymentBalanceRow:
    """One payment, what it states and where its money went."""

    payment_id: int
    lease_code: str
    received_on: date
    reference: str
    amount_cents: Cents
    applied_cents: Cents
    unapplied_cents: Cents

    @property
    def gap_cents(self) -> Cents:
        """What the payment states beyond what it applied and still holds."""
        return self.amount_cents - (self.applied_cents + self.unapplied_cents)

    @property
    def is_balanced(self) -> bool:
        return self.gap_cents == 0


@dataclass(frozen=True)
class PaymentBalanceTotal:
    """How many payments were looked at, how many do not account for themselves, and the gap."""

    payments: int
    unbalanced: int
    gap_cents: Cents


class PaymentBalanceService(AuditedComponent):
    """One query over every payment and the applications against it."""

    def rows(self, *, as_of: date) -> tuple[list[PaymentBalanceRow], PaymentBalanceTotal]:
        found = self._database.query(BALANCE_SQL, (as_of.isoformat(),))
        rows = [
            PaymentBalanceRow(
                payment_id=int(row["id"]),
                lease_code=str(row["lease_code"]),
                received_on=date.fromisoformat(str(row["received_on"])),
                reference=str(row["reference"] or ""),
                amount_cents=int(row["amount_cents"]),
                applied_cents=int(row["applied_cents"]),
                unapplied_cents=int(row["unapplied_cents"]),
            )
            for row in found
        ]
        total = PaymentBalanceTotal(
            payments=len(rows),
            unbalanced=sum(1 for row in rows if not row.is_balanced),
            gap_cents=sum(row.gap_cents for row in rows if not row.is_balanced),
        )
        return sorted(rows, key=lambda row: (row.is_balanced, row.payment_id)), total
