"""Two running leases on one unit over the same days.

A unit let twice is a rent roll that bills a space it cannot hand over, and the tenant who signed
second finds out on move-in day. The report pairs the leases on the same unit whose date ranges
overlap and counts the days they collide.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

OPEN_END = "9999-12-31"

OVERLAP_SQL = (
    "SELECT a.code AS first_code, b.code AS second_code, p.code AS property_code, "
    "u.code AS unit_code, a.start_date AS first_start, "
    "coalesce(a.end_date, ?) AS first_end, b.start_date AS second_start, "
    "coalesce(b.end_date, ?) AS second_end, a.base_rent_cents + b.base_rent_cents AS rent_cents, "
    "(julianday(min(coalesce(a.end_date, ?), coalesce(b.end_date, ?))) "
    " - julianday(max(a.start_date, b.start_date)) + 1) AS overlap_days "
    "FROM leases a JOIN leases b ON a.unit_id = b.unit_id AND a.id < b.id "
    "JOIN units u ON u.id = a.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE a.status IN ('active', 'holdover') AND b.status IN ('active', 'holdover') "
    "AND a.start_date <= coalesce(b.end_date, ?) AND b.start_date <= coalesce(a.end_date, ?) "
    "ORDER BY p.code, u.code, a.code"
)


@dataclass(frozen=True)
class OverlapRow:
    """Two running leases on one unit whose dates collide."""

    first_code: str
    second_code: str
    property_code: str
    unit_code: str
    first_start: date
    first_end: date
    second_start: date
    second_end: date
    rent_cents: Cents
    overlap_days: int


@dataclass(frozen=True)
class OverlapTotal:
    """How many units are let twice, the days they collide for, and the rent they both claim."""

    units: int
    overlaps: int
    days: int
    rent_cents: Cents


class LeaseOverlapService(AuditedComponent):
    """One self join over the running leases, paired on the unit."""

    def rows(self) -> tuple[list[OverlapRow], OverlapTotal]:
        found = self._database.query(
            OVERLAP_SQL, (OPEN_END, OPEN_END, OPEN_END, OPEN_END, OPEN_END, OPEN_END)
        )
        rows = [
            OverlapRow(
                first_code=str(row["first_code"]),
                second_code=str(row["second_code"]),
                property_code=str(row["property_code"]),
                unit_code=str(row["unit_code"]),
                first_start=date.fromisoformat(str(row["first_start"])),
                first_end=date.fromisoformat(str(row["first_end"])),
                second_start=date.fromisoformat(str(row["second_start"])),
                second_end=date.fromisoformat(str(row["second_end"])),
                rent_cents=int(row["rent_cents"]),
                overlap_days=int(row["overlap_days"] or 0),
            )
            for row in found
        ]
        units = int(self._database.scalar("SELECT count(*) FROM units") or 0)
        total = OverlapTotal(
            units=units,
            overlaps=len(rows),
            days=sum(row.overlap_days for row in rows),
            rent_cents=sum(row.rent_cents for row in rows),
        )
        return rows, total
