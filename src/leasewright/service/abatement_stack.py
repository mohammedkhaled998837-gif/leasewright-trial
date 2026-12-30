"""Concessions that overlap on one lease.

Two abatements over the same days both reduce the rent, so the tenant gets a concession twice for
one period and the office gives away more than it agreed. Each one reads as a term on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

STACK_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, a.id AS first_id, b.id AS second_id, "
    "a.start_date AS first_start, a.end_date AS first_end, a.percent_bp AS first_bp, "
    "b.start_date AS second_start, b.end_date AS second_end, b.percent_bp AS second_bp "
    "FROM rent_abatements a JOIN rent_abatements b ON a.lease_id = b.lease_id AND a.id < b.id "
    "JOIN leases l ON l.id = a.lease_id JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE a.start_date <= b.end_date AND b.start_date <= a.end_date "
    "ORDER BY p.code, l.code, a.start_date"
)


@dataclass(frozen=True)
class StackedAbatementRow:
    """Two concessions on one lease whose windows touch."""

    lease_code: str
    property_code: str
    first_id: int
    second_id: int
    first_start: date
    first_end: date
    first_bp: int
    second_start: date
    second_end: date
    second_bp: int

    @property
    def overlap_start(self) -> date:
        return max(self.first_start, self.second_start)

    @property
    def overlap_end(self) -> date:
        return min(self.first_end, self.second_end)

    @property
    def overlap_days(self) -> int:
        return (self.overlap_end - self.overlap_start).days + 1

    @property
    def stacked_bp(self) -> int:
        """The concession both windows grant over the days they share."""
        return self.first_bp + self.second_bp


@dataclass(frozen=True)
class StackedAbatementTotal:
    """How many pairs of windows overlap and how many days carry two concessions."""

    pairs: int
    days: int


class AbatementStackService(AuditedComponent):
    """One self-join over the concessions of a lease."""

    def rows(self, *, as_of: date) -> tuple[list[StackedAbatementRow], StackedAbatementTotal]:
        found = self._database.query(STACK_SQL)
        rows = [
            StackedAbatementRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                first_id=int(row["first_id"]),
                second_id=int(row["second_id"]),
                first_start=date.fromisoformat(str(row["first_start"])),
                first_end=date.fromisoformat(str(row["first_end"])),
                first_bp=int(row["first_bp"]),
                second_start=date.fromisoformat(str(row["second_start"])),
                second_end=date.fromisoformat(str(row["second_end"])),
                second_bp=int(row["second_bp"]),
            )
            for row in found
        ]
        total = StackedAbatementTotal(
            pairs=len(rows),
            days=sum(row.overlap_days for row in rows),
        )
        return sorted(rows, key=lambda row: (-row.overlap_days, row.lease_code)), total
