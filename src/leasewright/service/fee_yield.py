"""How much of the fees charged were actually collected, which is what a fee policy earns.

A fee is easy to charge and harder to collect: a late fee billed and left on the account is a number
in a report and not money. Nothing in the product said what share of the fees it charged came in.
This reads the fee lines billed in a window against what is still outstanding on them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000

FEE_SQL = (
    "SELECT p.code AS property_code, COALESCE(sum(il.amount_cents), 0) AS billed, "
    "COALESCE(sum(CASE WHEN b.status NOT IN ('draft', 'void') THEN b.outstanding_cents END), 0) "
    "AS outstanding, count(DISTINCT i.id) AS invoices "
    "FROM posting_lines il JOIN invoices i ON i.id = il.invoice_id "
    "JOIN charge_codes c ON c.id = il.charge_code_id "
    "JOIN balances b ON b.invoice_id = i.id "
    "JOIN leases l ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE c.kind = 'fee' AND il.posting_day BETWEEN ? AND ? "
    "AND (? IS NULL OR p.code = ?) "
    "GROUP BY p.code"
)


@dataclass(frozen=True)
class FeeRow:
    """One property's fee lines: what was charged and what is still owed on them."""

    property_code: str
    invoices: int
    billed_cents: Cents
    outstanding_cents: Cents

    @property
    def collected_cents(self) -> Cents:
        return max(self.billed_cents - self.outstanding_cents, 0)

    @property
    def yield_bp(self) -> int:
        if self.billed_cents <= 0:
            return 0
        return self.collected_cents * BASIS_POINTS // self.billed_cents


@dataclass(frozen=True)
class FeeTotal:
    """The window's fees and the share of them that came in."""

    invoices: int
    billed_cents: Cents
    outstanding_cents: Cents

    @property
    def collected_cents(self) -> Cents:
        return max(self.billed_cents - self.outstanding_cents, 0)

    @property
    def yield_bp(self) -> int:
        if self.billed_cents <= 0:
            return 0
        return self.collected_cents * BASIS_POINTS // self.billed_cents


class FeeYieldService(AuditedComponent):
    """One grouped query over the fee lines billed in a window."""

    def rows(
        self, *, start: date, end: date, property_code: str | None = None
    ) -> tuple[list[FeeRow], FeeTotal]:
        found = movements(
            self._database,
            FEE_SQL,
            (start.isoformat(), end.isoformat(), property_code, property_code),
            through=end,
        )
        rows = [
            FeeRow(
                property_code=row["property_code"],
                invoices=int(row["invoices"]),
                billed_cents=int(row["billed"]),
                outstanding_cents=int(row["outstanding"]),
            )
            for row in found
        ]
        total = FeeTotal(
            invoices=sum(row.invoices for row in rows),
            billed_cents=sum(row.billed_cents for row in rows),
            outstanding_cents=sum(row.outstanding_cents for row in rows),
        )
        return sorted(rows, key=lambda row: (row.yield_bp, row.property_code)), total
