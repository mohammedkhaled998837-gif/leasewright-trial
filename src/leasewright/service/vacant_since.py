"""Units nobody holds, and how long they have been empty.

The occupancy reports give a rate. This one names the units behind it: every unit with no running
lease, the last date it was let, and how many days it has stood empty as of the report day, so the
oldest vacancy is the first call rather than the average.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.vacancy import VACANT_UNITS_SQL
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class VacantRow:
    """One unit with no running lease."""

    property_code: str
    unit_code: str
    area_milli_sqm: int
    last_end: date | None
    last_rent_cents: Cents | None
    days_vacant: int | None


@dataclass(frozen=True)
class VacantTotal:
    """How many units there are, how many stand empty, and the rent the last leases carried."""

    units: int
    vacant: int
    rent_cents: Cents
    oldest_days: int


class VacantSinceService(AuditedComponent):
    """One query over the units with no running lease, with their last letting."""

    def rows(self, *, as_of: date) -> tuple[list[VacantRow], VacantTotal]:
        found = self._database.query(VACANT_UNITS_SQL, (as_of.isoformat(), as_of.isoformat()))
        rows = []
        for row in found:
            last_end = date.fromisoformat(str(row["last_end"])) if row["last_end"] else None
            rows.append(
                VacantRow(
                    property_code=str(row["property_code"]),
                    unit_code=str(row["unit_code"]),
                    area_milli_sqm=int(row["area_milli_sqm"] or 0),
                    last_end=last_end,
                    last_rent_cents=(
                        int(row["last_rent_cents"]) if row["last_rent_cents"] is not None else None
                    ),
                    days_vacant=(as_of - last_end).days if last_end is not None else None,
                )
            )
        units = int(self._database.scalar("SELECT count(*) FROM units") or 0)
        total = VacantTotal(
            units=units,
            vacant=len(rows),
            rent_cents=sum(row.last_rent_cents or 0 for row in rows),
            oldest_days=max((row.days_vacant or 0 for row in rows), default=0),
        )
        return rows, total
