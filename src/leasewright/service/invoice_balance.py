"""The total a bill states against the lines it carries.

An invoice is two records that have to agree: the lines, which say what was billed, and the total,
which says what the tenant owes. A total that does not follow from its lines is a bill nobody can
explain to the tenant, and the difference is money in whichever direction it falls.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

BALANCE_SQL = (
    "SELECT i.number, i.period_start, i.period_end, i.subtotal_cents, i.tax_cents, "
    "i.total_cents, l.code AS lease_code, "
    "COALESCE((SELECT sum(il.amount_cents) FROM invoice_lines il "
    "WHERE il.invoice_id = i.id), 0) AS lines_cents, "
    "COALESCE((SELECT sum(ia.amount_cents) FROM adjustments ia "
    "WHERE ia.invoice_id = i.id), 0) AS adjustments_cents "
    "FROM documents i JOIN leases l ON l.id = i.lease_id "
    "WHERE i.status != 'void' AND i.issue_date <= ? "
    "ORDER BY i.issue_date DESC, i.number"
)


@dataclass(frozen=True)
class InvoiceBalanceRow:
    """One bill, what its lines add to and what its header states."""

    number: str
    lease_code: str
    period_start: date
    period_end: date
    lines_cents: Cents
    adjustments_cents: Cents
    subtotal_cents: Cents
    tax_cents: Cents
    total_cents: Cents

    @property
    def lines_gap_cents(self) -> Cents:
        """What the header's subtotal states beyond the lines it carries."""
        return self.subtotal_cents - self.lines_cents

    @property
    def total_gap_cents(self) -> Cents:
        """What the total states beyond its subtotal, its tax and its adjustments."""
        return self.total_cents - (self.subtotal_cents + self.tax_cents + self.adjustments_cents)

    @property
    def is_balanced(self) -> bool:
        return self.lines_gap_cents == 0 and self.total_gap_cents == 0


@dataclass(frozen=True)
class InvoiceBalanceTotal:
    """How many bills were looked at, how many do not add up, and by how much."""

    invoices: int
    unbalanced: int
    gap_cents: Cents


class InvoiceBalanceService(AuditedComponent):
    """One query over the bills and the lines they carry."""

    def rows(self, *, as_of: date) -> tuple[list[InvoiceBalanceRow], InvoiceBalanceTotal]:
        found = movements(self._database, BALANCE_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            InvoiceBalanceRow(
                number=str(row["number"]),
                lease_code=str(row["lease_code"]),
                period_start=date.fromisoformat(str(row["period_start"])),
                period_end=date.fromisoformat(str(row["period_end"])),
                lines_cents=int(row["lines_cents"]),
                adjustments_cents=int(row["adjustments_cents"]),
                subtotal_cents=int(row["subtotal_cents"]),
                tax_cents=int(row["tax_cents"]),
                total_cents=int(row["total_cents"]),
            )
            for row in found
        ]
        total = InvoiceBalanceTotal(
            invoices=len(rows),
            unbalanced=sum(1 for row in rows if not row.is_balanced),
            gap_cents=sum(
                row.lines_gap_cents + row.total_gap_cents for row in rows if not row.is_balanced
            ),
        )
        return sorted(rows, key=lambda row: (row.is_balanced, row.number)), total
