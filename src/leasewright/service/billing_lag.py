"""How many days after a period ends its invoice is raised, which is what a close depends on.

A close that runs late pushes every report and every collection call with it, and no report measured
it: the invoices were either issued or not. This measures the days between the end of the period an
invoice covers and the day it was issued, so the office can see whether billing keeps up with the
calendar.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

LAG_SQL = (
    "SELECT i.number, i.period_end, i.issue_date, p.code AS property_code "
    "FROM billings m JOIN invoices i ON i.id = m.invoice_id JOIN leases l "
    "ON l.id = i.lease_id JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE m.kind = 'invoice' AND i.issue_date BETWEEN ? AND ? AND (? IS NULL OR p.code = ?) "
    "ORDER BY i.issue_date, i.number"
)


@dataclass(frozen=True)
class LagRow:
    """One invoice: the days between the end of its period and the day it was issued."""

    number: str
    property_code: str
    period_end: date
    issued_on: date

    @property
    def days(self) -> int:
        return (self.issued_on - self.period_end).days


@dataclass(frozen=True)
class LagTotal:
    """The invoices issued in the window and how many days after their period they went out."""

    invoices: int
    days: int
    worst_days: int

    @property
    def average_days(self) -> float:
        if self.invoices <= 0:
            return 0.0
        return round(self.days / self.invoices, 1)


class BillingLagService(AuditedComponent):
    """One query over the invoices issued in a window."""

    def rows(
        self, *, start: date, end: date, property_code: str | None = None
    ) -> tuple[list[LagRow], LagTotal]:
        found = movements(
            self._database,
            LAG_SQL,
            (start.isoformat(), end.isoformat(), property_code, property_code),
        )
        rows = [
            LagRow(
                number=row["number"],
                property_code=row["property_code"],
                period_end=date.fromisoformat(str(row["period_end"])),
                issued_on=date.fromisoformat(str(row["issue_date"])),
            )
            for row in found
        ]
        total = LagTotal(
            invoices=len(rows),
            days=sum(row.days for row in rows),
            worst_days=max((row.days for row in rows), default=0),
        )
        return sorted(rows, key=lambda row: (-row.days, row.number)), total
