"""Money applied to a bill that had not been issued when it arrived.

Cash can arrive before the invoice it settles, and then it waits as unapplied credit. Money already
matched to a bill dated after it arrived says the application was made against the wrong record,
and the ageing of both the cash and the invoice are then wrong together.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

ORDER_SQL = (
    "SELECT p.id AS payment_id, i.number, l.code AS lease_code, p.received_on, i.issue_date, "
    "pa.amount_cents "
    "FROM matched pa "
    "JOIN payments p ON p.id = pa.payment_id "
    "JOIN invoices i ON i.id = pa.invoice_id "
    "JOIN leases l ON l.id = p.lease_id "
    "WHERE p.received_on < i.issue_date AND p.received_on <= ? "
    "ORDER BY p.received_on, i.number"
)


@dataclass(frozen=True)
class CashBeforeBillRow:
    """One application where the cash landed before the bill existed."""

    payment_id: int
    lease_code: str
    invoice_number: str
    received_on: date
    issue_date: date
    amount_cents: Cents

    @property
    def days_early(self) -> int:
        """How many days before the bill the money was applied to it."""
        return (self.issue_date - self.received_on).days


@dataclass(frozen=True)
class CashBeforeBillTotal:
    """How many applications were looked at and what was matched too early."""

    applications: int
    early: int
    early_cents: Cents


class CashBeforeBillService(AuditedComponent):
    """One query over the applications, the payments and the bills they settle."""

    def rows(self, *, as_of: date) -> tuple[list[CashBeforeBillRow], CashBeforeBillTotal]:
        found = movements(self._database, ORDER_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            CashBeforeBillRow(
                payment_id=int(row["payment_id"]),
                lease_code=str(row["lease_code"]),
                invoice_number=str(row["number"]),
                received_on=date.fromisoformat(str(row["received_on"])),
                issue_date=date.fromisoformat(str(row["issue_date"])),
                amount_cents=int(row["amount_cents"]),
            )
            for row in found
        ]
        total = CashBeforeBillTotal(
            applications=len(rows),
            early=len(rows),
            early_cents=sum(row.amount_cents for row in rows),
        )
        return sorted(rows, key=lambda row: (-row.days_early, row.invoice_number)), total
