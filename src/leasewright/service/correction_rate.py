"""How often a bill is corrected, which is the quality of the billing, not of the debt.

A credit note or a write-off is recorded as money and never as a defect. A property whose invoices
are corrected once in five is billing from bad data, and that reads the same as a clean property on
every money report. This counts the adjustments against the invoices issued in the same window.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000

ISSUED_SQL = (
    "SELECT count(*) AS invoices FROM invoices i JOIN leases l ON l.id = i.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE i.issue_date BETWEEN ? AND ?"
)

ADJUSTED_SQL = (
    "SELECT count(*) AS corrections FROM invoice_adjustments a "
    "JOIN invoices i ON i.id = a.invoice_id "
    "WHERE substr(a.created_at, 1, 10) BETWEEN ? AND ?"
)


@dataclass(frozen=True)
class CorrectionRate:
    """The invoices issued in a window and how many of them needed a correction."""

    invoices: int
    corrections: int

    @property
    def rate_bp(self) -> int:
        if self.invoices <= 0:
            return 0
        return self.corrections * BASIS_POINTS // self.invoices


class CorrectionRateService(AuditedComponent):
    """Two counts: what was issued and what had to be corrected."""

    def build(self, *, start: date, end: date) -> CorrectionRate:
        issued = self._database.query(ISSUED_SQL, (start.isoformat(), end.isoformat()))
        adjusted = self._database.query(ADJUSTED_SQL, (start.isoformat(), end.isoformat()))
        return CorrectionRate(
            invoices=int(issued[0]["invoices"]),
            corrections=int(adjusted[0]["corrections"]),
        )
