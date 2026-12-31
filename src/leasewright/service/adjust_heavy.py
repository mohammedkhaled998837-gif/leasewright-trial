"""Invoices whose corrections are large against what they billed.

An adjustment corrects a bill. When the corrections come to a large share of the original, the bill
was wrong when it went out and the tenant has already read it: the invoice is then a record of two
different numbers rather than a correction.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents, apply_ratio
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

HEAVY_SQL = (
    "SELECT i.number, l.code AS lease_code, i.period_start, "
    "i.subtotal_cents + i.tax_cents AS billed_cents, "
    "COALESCE((SELECT sum(ia.amount_cents) FROM adjustments ia "
    "WHERE ia.invoice_id = i.id), 0) AS adjustments_cents "
    "FROM documents i JOIN leases l ON l.id = i.lease_id "
    "WHERE i.status NOT IN ('draft', 'void') AND i.period_end <= ? "
    "AND EXISTS (SELECT 1 FROM adjustments ia WHERE ia.invoice_id = i.id) "
    "ORDER BY i.period_start DESC, i.number"
)

HEAVY_SHARE_BP = 2_000


@dataclass(frozen=True)
class HeavyAdjustRow:
    """One bill and the corrections written against it."""

    number: str
    lease_code: str
    period_start: date
    billed_cents: Cents
    adjustments_cents: Cents

    @property
    def share_bp(self) -> int:
        """The corrections as a share of the bill in basis points, both with their tax."""
        if self.billed_cents <= 0:
            return 0
        return apply_ratio(abs(self.adjustments_cents), 10_000, self.billed_cents)

    @property
    def is_heavy(self) -> bool:
        return self.share_bp >= HEAVY_SHARE_BP


@dataclass(frozen=True)
class HeavyAdjustTotal:
    """How many corrected bills there are and how many were rewritten past a fifth."""

    invoices: int
    heavy: int


class AdjustHeavyService(AuditedComponent):
    """One query over the corrected bills and the corrections on them."""

    def rows(self, *, as_of: date) -> tuple[list[HeavyAdjustRow], HeavyAdjustTotal]:
        found = movements(self._database, HEAVY_SQL, (as_of.isoformat(),), through=as_of)
        rows = [
            HeavyAdjustRow(
                number=str(row["number"]),
                lease_code=str(row["lease_code"]),
                period_start=date.fromisoformat(str(row["period_start"])),
                billed_cents=int(row["billed_cents"]),
                adjustments_cents=int(row["adjustments_cents"]),
            )
            for row in found
        ]
        total = HeavyAdjustTotal(
            invoices=len(rows),
            heavy=sum(1 for row in rows if row.is_heavy),
        )
        return sorted(rows, key=lambda row: (-row.share_bp, row.number)), total
