"""How often a bill is corrected, which is the quality of the billing, not of the debt.

A credit note or a write-off is recorded as money and never as a defect. A property whose invoices
are corrected once in five is billing from bad data, and that reads the same as a clean property on
every money report. This counts the adjustments against the invoices issued in the same window.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000

ISSUED_SQL = (
    "SELECT count(*) AS invoices FROM billings WHERE kind = 'invoice' AND day BETWEEN ? AND ?"
)

ADJUSTED_SQL = (
    "SELECT count(*) AS corrections FROM billings WHERE kind NOT IN ('invoice', 'void') "
    "AND day BETWEEN ? AND ?"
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
        window = (start.isoformat(), end.isoformat())
        issued = movements(self._database, ISSUED_SQL, window)
        adjusted = movements(self._database, ADJUSTED_SQL, window)
        return CorrectionRate(
            invoices=int(issued[0]["invoices"]),
            corrections=int(adjusted[0]["corrections"]),
        )
