"""Invoices that carry taxable lines and no tax.

A taxable line says the tenant owes tax on it. An invoice whose tax is zero while its lines are
taxable either billed at a zero rate by mistake or lost the tax somewhere between the line and the
header, and the money never reaches the return.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

MISSING_TAX_SQL = (
    "SELECT i.number, l.code AS lease_code, i.period_start, i.tax_cents, "
    "COALESCE((SELECT sum(il.amount_cents) FROM invoice_lines il "
    "WHERE il.invoice_id = i.id AND il.taxable = 1), 0) AS taxable_cents "
    "FROM documents i JOIN leases l ON l.id = i.lease_id "
    "WHERE i.status != 'void' AND i.tax_cents = 0 AND i.period_end <= ? "
    "AND EXISTS (SELECT 1 FROM invoice_lines il WHERE il.invoice_id = i.id AND il.taxable = 1) "
    "ORDER BY i.period_start DESC, i.number"
)


@dataclass(frozen=True)
class MissingTaxRow:
    """One bill with taxable lines and no tax on the header."""

    number: str
    lease_code: str
    period_start: date
    taxable_cents: Cents
    tax_cents: Cents


@dataclass(frozen=True)
class MissingTaxTotal:
    """How many bills carry taxable lines, how many of those charged no tax, and the base."""

    invoices: int
    missing: int
    taxable_cents: Cents


class MissingTaxService(AuditedComponent):
    """One query over the bills whose tax is zero while their lines are taxable."""

    def rows(self, *, as_of: date) -> tuple[list[MissingTaxRow], MissingTaxTotal]:
        found = movements(self._database, MISSING_TAX_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            MissingTaxRow(
                number=str(row["number"]),
                lease_code=str(row["lease_code"]),
                period_start=date.fromisoformat(str(row["period_start"])),
                taxable_cents=int(row["taxable_cents"]),
                tax_cents=int(row["tax_cents"]),
            )
            for row in found
        ]
        total = MissingTaxTotal(
            invoices=len(rows),
            missing=len(rows),
            taxable_cents=sum(row.taxable_cents for row in rows),
        )
        return sorted(rows, key=lambda row: (-row.taxable_cents, row.number)), total
