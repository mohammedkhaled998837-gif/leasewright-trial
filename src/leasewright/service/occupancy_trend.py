"""Occupancy at the end of each of the last months, which is the shape a single day cannot show.

The occupancy report states today: how many units are let, what share of the area that is and what
the leases bring in. A board asks whether it is getting better, and one day cannot answer that. This
walks the month ends backwards and states the share at each one, so a fall that a single day hid
behind a good month is visible as the run of months it happened in.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import month_end, month_period
from leasewright.money import apply_ratio
from leasewright.wiring import AuditedComponent

UNITS_SQL = (
    "SELECT count(u.id) AS units, COALESCE(sum(u.area_milli_sqm), 0) AS area "
    "FROM units u JOIN properties p ON p.id = u.property_id WHERE (? IS NULL OR p.code = ?)"
)

LET_SQL = (
    "SELECT count(DISTINCT u.id) AS let_units, "
    "COALESCE(sum(DISTINCT u.area_milli_sqm), 0) AS let_area "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?)"
)

MONTHS_IN_YEAR = 12


@dataclass(frozen=True)
class OccupancyTrendRow:
    """One month end: how many units were let, the share of them and the share of the area."""

    month: str
    units: int
    let_units: int
    unit_occupancy_bp: int
    area_occupancy_bp: int


class OccupancyTrendService(AuditedComponent):
    """One query per month end, because occupancy is a state rather than a sum over a range."""

    def months(
        self,
        *,
        as_of: date,
        months: int = 12,
        property_code: str | None = None,
    ) -> list[OccupancyTrendRow]:
        rows: list[OccupancyTrendRow] = []
        for offset in range(months - 1, -1, -1):
            window = month_period(*_year_month(as_of, -offset))
            end = month_end(window.start)
            units = self._database.query_one(UNITS_SQL, (property_code, property_code))
            let = self._database.query_one(
                LET_SQL,
                (end.isoformat(), end.isoformat(), property_code, property_code),
            )
            total_units = int(units["units"]) if units is not None else 0
            total_area = int(units["area"]) if units is not None else 0
            let_units = int(let["let_units"]) if let is not None else 0
            let_area = int(let["let_area"]) if let is not None else 0
            rows.append(
                OccupancyTrendRow(
                    month=window.start.isoformat()[:7],
                    units=total_units,
                    let_units=let_units,
                    unit_occupancy_bp=apply_ratio(10_000, let_units, total_units)
                    if total_units
                    else 0,
                    area_occupancy_bp=apply_ratio(10_000, let_area, total_area)
                    if total_area
                    else 0,
                )
            )
        return rows


def _year_month(day: date, offset: int) -> tuple[int, int]:
    """The year and month ``offset`` whole months from ``day``, negative going back."""
    index = day.year * MONTHS_IN_YEAR + (day.month - 1) + offset
    return index // MONTHS_IN_YEAR, index % MONTHS_IN_YEAR + 1
