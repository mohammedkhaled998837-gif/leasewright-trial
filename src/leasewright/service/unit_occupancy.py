"""The status a unit carries against the leases that actually run on it.

A unit says whether it is let. The leases say who is in it. When the two disagree the rent roll
counts a let unit nobody rents, or misses a tenant the office is billing, and both the occupancy
and the vacancy cost are wrong from that day on.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

OCCUPANCY_SQL = (
    "SELECT u.code AS unit_code, p.code AS property_code, u.status AS unit_status, "
    "(SELECT count(*) FROM leases l WHERE l.unit_id = u.id "
    "AND l.status IN ('active', 'holdover')) AS running_leases, "
    "(SELECT group_concat(l.code, ', ') FROM leases l WHERE l.unit_id = u.id "
    "AND l.status IN ('active', 'holdover')) AS lease_codes "
    "FROM units u JOIN properties p ON p.id = u.property_id "
    "ORDER BY p.code, u.code"
)


@dataclass(frozen=True)
class UnitOccupancyRow:
    """One unit, the status it carries and the leases that run on it."""

    unit_code: str
    property_code: str
    unit_status: str
    running_leases: int
    lease_codes: str

    @property
    def says_let(self) -> bool:
        return self.unit_status == "occupied"

    @property
    def is_let(self) -> bool:
        return self.running_leases > 0

    @property
    def disagrees(self) -> bool:
        """A unit out of service is neither let nor vacant, so its status is its own answer."""
        if self.unit_status == "out_of_service":
            return False
        return self.says_let != self.is_let

    @property
    def explanation(self) -> str:
        """What the disagreement is, in the words an operator would use."""
        if not self.disagrees:
            return ""
        if self.says_let:
            return "marked let, no running lease"
        return "let, but marked vacant"


@dataclass(frozen=True)
class UnitOccupancyTotal:
    """How many units were looked at and how many disagree with their leases."""

    units: int
    disagreeing: int
    marked_let: int
    marked_vacant: int


class UnitOccupancyService(AuditedComponent):
    """One query over the units and the leases that run on them."""

    def rows(self, *, as_of: date) -> tuple[list[UnitOccupancyRow], UnitOccupancyTotal]:
        found = self._database.query(OCCUPANCY_SQL)
        rows = [
            UnitOccupancyRow(
                unit_code=str(row["unit_code"]),
                property_code=str(row["property_code"]),
                unit_status=str(row["unit_status"]),
                running_leases=int(row["running_leases"]),
                lease_codes=str(row["lease_codes"] or ""),
            )
            for row in found
        ]
        disagreeing = [row for row in rows if row.disagrees]
        total = UnitOccupancyTotal(
            units=len(rows),
            disagreeing=len(disagreeing),
            marked_let=sum(1 for row in disagreeing if row.says_let),
            marked_vacant=sum(1 for row in disagreeing if not row.says_let),
        )
        return sorted(rows, key=lambda row: (not row.disagrees, row.unit_code)), total
