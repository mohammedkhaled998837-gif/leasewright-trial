"""Reading invoices back: one row, one page, and what has touched it.

Split from the store that writes them, which had grown past the size where the next method belonged
in it. These are the reads a report, a statement or another store asks for; nothing here writes, so
the write side keeps its transactions to itself.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from leasewright.domain.payments import OpenInvoice
from leasewright.errors import UnusableInput
from leasewright.models.enums import InvoiceStatus
from leasewright.models.money_docs import Invoice, InvoiceLine
from leasewright.money import Cents
from leasewright.store.base import paginate, require_row
from leasewright.wiring import AuditedComponent

OUTSTANDING_SQL = (
    "SELECT CASE WHEN status='void' THEN 0 ELSE outstanding_cents END "
    "FROM invoice_balances WHERE invoice_id = ?"
)


class InvoiceRecords(AuditedComponent):
    def get(self, invoice_id: int) -> Invoice:
        row = self._database.query_one("SELECT * FROM dated_invoices WHERE id = ?", (invoice_id,))
        return Invoice.from_row(require_row(row, "invoice", invoice_id))

    def by_number(self, number: str) -> Invoice:
        row = self._database.query_one("SELECT * FROM dated_invoices WHERE number = ?", (number,))
        return Invoice.from_row(require_row(row, "invoice", number))

    def lines(self, invoice_id: int) -> list[InvoiceLine]:
        rows = self._database.query(
            "SELECT * FROM invoice_lines WHERE invoice_id = ? ORDER BY id", (invoice_id,)
        )
        return [InvoiceLine.from_row(row) for row in rows]

    def all(
        self,
        *,
        lease_id: int | None = None,
        status: InvoiceStatus | None = None,
        period_from: date | None = None,
        period_to: date | None = None,
        property_code: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Invoice]:
        """Invoices, newest period first, narrowed by lease, status or period.

        The period bounds are inclusive and compare against the period the
        invoice covers, not the day it was raised: a manager reviewing a quarter
        wants the quarter's billing, whatever day the run happened.
        """
        limit, offset = paginate(limit, offset)
        status_value = status.value if status else None
        start = None if period_from is None else period_from.isoformat()
        end = None if period_to is None else period_to.isoformat()
        rows = self._database.query(
            "SELECT * FROM dated_invoices i WHERE (? IS NULL OR i.lease_id = ?) "
            "AND (? IS NULL OR i.status = ?) "
            "AND (? IS NULL OR i.period_start >= ?) AND (? IS NULL OR i.period_start <= ?) "
            "AND (? IS NULL OR EXISTS (SELECT 1 FROM leases l JOIN units u "
            "ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
            "WHERE l.id = i.lease_id AND p.code = ?)) "
            "ORDER BY i.period_start DESC, i.number LIMIT ? OFFSET ?",
            (
                lease_id,
                lease_id,
                status_value,
                status_value,
                start,
                start,
                end,
                end,
                property_code,
                property_code,
                limit,
                offset,
            ),
        )
        return [Invoice.from_row(row) for row in rows]

    def outstanding(self, invoice_id: int) -> Cents:
        value = self._database.scalar(OUTSTANDING_SQL, (invoice_id,))
        if value is None:
            raise UnusableInput(f"no invoice with id {invoice_id}", invoice_id=invoice_id)
        return int(value)

    def open_invoices(self, *, lease_id: int | None = None) -> list[OpenInvoice]:
        """Every issued or part-paid invoice with something still owed."""
        rows = self._database.query(
            "SELECT invoice_id AS id, number, due_date, outstanding_cents AS outstanding "
            "FROM invoice_balances "
            "WHERE status IN (?, ?) AND (? IS NULL OR lease_id = ?) "
            "AND outstanding_cents > 0 ORDER BY due_date, number",
            (
                InvoiceStatus.ISSUED.value,
                InvoiceStatus.PART_PAID.value,
                lease_id,
                lease_id,
            ),
        )
        return [
            OpenInvoice(
                invoice_id=row["id"],
                number=row["number"],
                due_date=date.fromisoformat(row["due_date"]),
                outstanding_cents=int(row["outstanding"]),
            )
            for row in rows
        ]

    def write_offs(self, invoice_id: int) -> list[dict[str, Any]]:
        """Every write-off on an invoice, with the reversal when there is one."""
        rows = self._database.query(
            "SELECT id, amount_cents, reason, occurred_at, reversed_on, reversal_reason "
            "FROM write_offs WHERE invoice_id = ? ORDER BY id",
            (invoice_id,),
        )
        return [
            {
                "id": int(row["id"]),
                "amount_cents": int(row["amount_cents"]),
                "reason": row["reason"],
                "occurred_at": row["occurred_at"],
                "reversed_on": row["reversed_on"],
                "reversal_reason": row["reversal_reason"],
            }
            for row in rows
        ]

    def applied(self, invoice_id: int) -> Cents:
        """How much of the bill is settled by payments.

        Not ``total - outstanding``: that difference also carries anything written off, and a
        lost debt is not money paid. Reading it that way made a write-off refuse a credit the
        tenant was owed.
        """
        rows = self._database.query(
            "SELECT COALESCE(sum(amount_cents), 0) AS applied FROM payment_applications "
            "WHERE invoice_id = ?",
            (invoice_id,),
        )
        return Cents(int(rows[0]["applied"])) if rows else Cents(0)

    def adjustments(self, invoice_id: int) -> list[dict[str, Any]]:
        rows = self._database.query(
            "SELECT id, amount_cents, tax_cents, reason, created_at FROM invoice_adjustments "
            "WHERE invoice_id = ? ORDER BY id",
            (invoice_id,),
        )
        return [
            {
                "id": row["id"],
                "amount_cents": row["amount_cents"],
                "tax_cents": row["tax_cents"],
                "reason": row["reason"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]
