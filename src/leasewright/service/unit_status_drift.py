"""Units whose recorded status disagrees with the leases on them.

The unit status and the lease status are two records of the same fact. When they part, every
report that trusts one of them is wrong: occupancy counts an occupied unit that nobody holds, or a
vacant one that a tenant is paying for. The report names each unit where the two disagree and
which way.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

DRIFT_SQL = (
    "WITH held AS (SELECT l.unit_id, l.code, l.start_date FROM leases l "
    "WHERE l.status IN ('active', 'holdover') "
    "OR (l.status = 'terminated' AND l.terminated_on >= ?)) "
    "SELECT p.code AS property_code, u.code AS unit_code, u.status AS unit_status, "
    "(SELECT h.code FROM held h WHERE h.unit_id = u.id ORDER BY h.start_date LIMIT 1) "
    "AS running_lease FROM units u JOIN properties p ON p.id = u.property_id "
    "WHERE (u.status = 'occupied' AND running_lease IS NULL) "
    "OR (u.status = 'vacant' AND running_lease IS NOT NULL) "
    "ORDER BY p.code, u.code"
)


@dataclass(frozen=True)
class DriftRow:
    """One unit whose status and its leases disagree."""

    property_code: str
    unit_code: str
    unit_status: str
    running_lease: str | None

    @property
    def direction(self) -> str:
        """Which record is claiming the unit, in the words the report prints."""
        if self.unit_status == "occupied":
            return "marked occupied, no running lease"
        return "marked vacant, a running lease sits on it"


@dataclass(frozen=True)
class DriftTotal:
    """How many units there are, how many disagree, and how many of those claim occupancy."""

    units: int
    drifted: int
    claiming_occupied: int


class UnitStatusDriftService(AuditedComponent):
    """One query pairing each unit's status with the running lease on it."""

    def rows(self, *, today: date) -> tuple[list[DriftRow], DriftTotal]:
        found = self._database.query(DRIFT_SQL, (today.isoformat(),))
        rows = [
            DriftRow(
                property_code=str(row["property_code"]),
                unit_code=str(row["unit_code"]),
                unit_status=str(row["unit_status"]),
                running_lease=(
                    str(row["running_lease"]) if row["running_lease"] is not None else None
                ),
            )
            for row in found
        ]
        units = int(self._database.scalar("SELECT count(*) FROM units") or 0)
        total = DriftTotal(
            units=units,
            drifted=len(rows),
            claiming_occupied=sum(1 for row in rows if row.unit_status == "occupied"),
        )
        return rows, total
