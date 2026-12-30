"""The invoice register: a period's billing added up by month, with the tax and what is unpaid.

The invoice list answers "which invoices exist". An accountant closing a quarter asks a
different question: what did we bill each month, how much of it was tax, and how much of it is
still open. This groups the invoices by the month they bill and adds the three, so the register
reconciles against the ledger without anyone re-adding a list.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

REGISTER_SQL = (
    "SELECT substr(i.period_start, 1, 7) AS month, count(*) AS invoices, "
    "COALESCE(sum(i.subtotal_cents), 0) AS subtotal, "
    "COALESCE(sum(i.tax_cents), 0) AS tax, "
    "COALESCE(sum(i.total_cents), 0) AS total, "
    "COALESCE(sum(CASE WHEN b.status IN ('issued', 'part_paid') "
    "THEN b.outstanding_cents ELSE 0 END), 0) AS outstanding "
    "FROM invoices i LEFT JOIN invoice_balances b ON b.invoice_id = i.id "
    "WHERE i.period_start >= ? AND i.period_start <= ? AND i.status != 'void' "
    "AND (? IS NULL OR i.lease_id IN (SELECT l.id FROM leases l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id WHERE p.code = ?)) "
    "GROUP BY month ORDER BY month"
)


@dataclass(frozen=True)
class RegisterRow:
    """One month of billing: how many invoices, what they billed, the tax, what is still open."""

    month: str
    invoices: int
    subtotal_cents: Cents
    tax_cents: Cents
    total_cents: Cents
    outstanding_cents: Cents


@dataclass(frozen=True)
class RegisterTotal:
    invoices: int
    subtotal_cents: Cents
    tax_cents: Cents
    total_cents: Cents
    outstanding_cents: Cents


class RegisterService(AuditedComponent):
    """One grouped query: the register is the invoice table read by month."""

    def register(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[RegisterRow]:
        rows = self._database.query(
            REGISTER_SQL,
            (from_date.isoformat(), to_date.isoformat(), property_code, property_code),
        )
        return [
            RegisterRow(
                month=row["month"],
                invoices=int(row["invoices"]),
                subtotal_cents=int(row["subtotal"]),
                tax_cents=int(row["tax"]),
                total_cents=int(row["total"]),
                outstanding_cents=int(row["outstanding"]),
            )
            for row in rows
        ]

    def totals(self, rows: list[RegisterRow]) -> RegisterTotal:
        """The whole window added up, which is the line the register closes on."""
        return RegisterTotal(
            invoices=sum(row.invoices for row in rows),
            subtotal_cents=sum(row.subtotal_cents for row in rows),
            tax_cents=sum(row.tax_cents for row in rows),
            total_cents=sum(row.total_cents for row in rows),
            outstanding_cents=sum(row.outstanding_cents for row in rows),
        )
