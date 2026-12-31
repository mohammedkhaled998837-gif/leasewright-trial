"""Bills that were issued asking for nothing.

An invoice with a zero total is a document the tenant receives and owes nothing on. Sometimes that
is right - a fully abated month - and sometimes the lines were lost between the draft and the
issue. Either way it is a bill in the ledger that collects no money.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

ZERO_SQL = (
    "SELECT i.number, l.code AS lease_code, p.code AS property_code, i.period_start, "
    "i.period_end, i.total_cents, "
    "(SELECT count(*) FROM invoice_lines il WHERE il.invoice_id = i.id) AS lines "
    "FROM documents i JOIN leases l ON l.id = i.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE i.status != 'void' AND i.total_cents = 0 AND i.period_end <= ? "
    "ORDER BY i.period_start DESC, i.number"
)


@dataclass(frozen=True)
class ZeroInvoiceRow:
    """One issued bill whose total is nothing."""

    number: str
    lease_code: str
    property_code: str
    period_start: date
    period_end: date
    lines: int

    @property
    def is_empty(self) -> bool:
        """No lines at all, so the bill carries nothing the tenant could be shown."""
        return self.lines == 0


@dataclass(frozen=True)
class ZeroInvoiceTotal:
    """How many zero bills were found and how many of them carry no line at all."""

    invoices: int
    empty: int


class ZeroInvoiceService(AuditedComponent):
    """One query over the bills whose total is zero."""

    def rows(self, *, as_of: date) -> tuple[list[ZeroInvoiceRow], ZeroInvoiceTotal]:
        found = movements(self._database, ZERO_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            ZeroInvoiceRow(
                number=str(row["number"]),
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                period_start=date.fromisoformat(str(row["period_start"])),
                period_end=date.fromisoformat(str(row["period_end"])),
                lines=int(row["lines"]),
            )
            for row in found
        ]
        total = ZeroInvoiceTotal(
            invoices=len(rows),
            empty=sum(1 for row in rows if row.is_empty),
        )
        return sorted(rows, key=lambda row: (not row.is_empty, row.number)), total
