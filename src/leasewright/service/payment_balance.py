"""The money a payment states against the money it accounts for.

A payment is one amount in and two places it can be: applied to invoices, or still unapplied. If
the three do not agree, the cash book and the ledger are telling different stories about the same
cheque, and the difference is money nobody can place.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

# Rewind the stored remainder by later postings. Recomputing both sides from
# applications would conceal the discrepancy this reconciliation is meant to find.
BALANCE_SQL = """
SELECT p.id,p.received_on,p.reference,l.code AS lease_code,
       sum(CASE WHEN m.account='cash' AND m.day<=c.day THEN m.amount_cents ELSE 0 END)
           AS amount_cents,
       sum(CASE WHEN m.account='application' AND m.day<=c.day THEN m.amount_cents ELSE 0 END)
           AS applied_cents,
       p.unapplied_cents+sum(CASE WHEN m.day<=c.day THEN 0
                                WHEN m.account='cash' THEN -m.amount_cents
                                ELSE m.amount_cents END) AS unapplied_cents
FROM payments p JOIN leases l ON l.id=p.lease_id
JOIN movements m ON m.payment_id=p.id CROSS JOIN cutoff c
WHERE p.received_on<=c.day GROUP BY p.id ORDER BY p.received_on DESC,p.id DESC
"""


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
        found = movements(self._database, BALANCE_SQL, through=as_of)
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
