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
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

REGISTER_SQL = """
SELECT substr(m.posting_day,1,7) AS month,sum(m.kind='invoice') AS invoices,
       sum(m.amount_cents-m.tax_cents) AS subtotal,sum(m.tax_cents) AS tax,
       sum(m.amount_cents) AS total,
       sum(CASE WHEN m.kind='invoice' AND b.status IN ('issued','part_paid')
                THEN b.outstanding_cents ELSE 0 END) AS outstanding
FROM billings m LEFT JOIN balances b USING(invoice_id)
JOIN leases l ON l.id=m.lease_id JOIN units u ON u.id=l.unit_id
JOIN properties p ON p.id=u.property_id
WHERE m.posting_day BETWEEN ? AND ? AND (? IS NULL OR p.code=?)
GROUP BY month ORDER BY month
"""


@dataclass(frozen=True)
class RegisterRow:
    """One month of billing: how many invoices, what they billed, the tax, what is still open."""

    month: str
    invoices: int
    subtotal_cents: Cents
    tax_cents: Cents
    total_cents: Cents
    outstanding_cents: Cents
    window_outstanding_cents: Cents | None = None


@dataclass(frozen=True)
class RegisterTotal:
    invoices: int
    subtotal_cents: Cents
    tax_cents: Cents
    total_cents: Cents
    outstanding_cents: Cents


class RegisterService(AuditedComponent):
    """The same register at the month ends and at the end of the window."""

    def register(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[RegisterRow]:
        window = (from_date.isoformat(), to_date.isoformat(), property_code, property_code)
        # The monthly column closes each month independently. A later payment
        # in the same window changes the footer but never reopens a month.
        rows = movements(self._database, REGISTER_SQL, window, through=to_date, monthly=True)
        closing = {
            row["month"]: int(row["outstanding"])
            for row in movements(self._database, REGISTER_SQL, window, through=to_date)
        }
        return [
            RegisterRow(
                month=row["month"],
                invoices=int(row["invoices"]),
                subtotal_cents=int(row["subtotal"]),
                tax_cents=int(row["tax"]),
                total_cents=int(row["total"]),
                outstanding_cents=int(row["outstanding"]),
                window_outstanding_cents=closing[row["month"]],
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
            outstanding_cents=sum(
                row.window_outstanding_cents
                if row.window_outstanding_cents is not None
                else row.outstanding_cents
                for row in rows
            ),
        )
