"""What a square metre of let area bills a year, which compares two properties on income."

Rent per square metre is one number and the service charge is another, and a property that bills a
large shared cost on a modest rent reads low on rent alone. This states everything billed
area it was billed on, so the density of income is comparable between properties of different size.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.revenue_mix import RevenueMixService
from leasewright.wiring import AuditedComponent

AREA_SQL = (
    "SELECT p.code AS property_code, COALESCE(sum(u.area_milli_sqm), 0) AS area "
    "FROM units u JOIN properties p ON p.id = u.property_id "
    "WHERE EXISTS (SELECT 1 FROM tenancies l WHERE l.unit_id=u.id "
    "AND l.start_date <= ? AND l.through_date >= ?) AND (? IS NULL OR p.code = ?) "
    "GROUP BY p.code"
)


@dataclass(frozen=True)
class DensityRow:
    """One property's billing against the area that earned it."""

    property_code: str
    billed_cents: Cents
    area_milli_sqm: int

    @property
    def per_sqm_cents(self) -> Cents:
        """What the property bills a square metre for the window, in cents."""
        if self.area_milli_sqm <= 0:
            return 0
        return self.billed_cents * 1000 // self.area_milli_sqm


class IncomeDensityService(AuditedComponent):
    """The revenue mix the product already builds, read against the let area."""

    def rows(self, *, start: date, end: date, property_code: str | None = None) -> list[DensityRow]:
        mix = RevenueMixService(self._database, self._audit).by_property(
            from_date=start, to_date=end, property_code=property_code
        )
        area = {
            row["property_code"]: int(row["area"])
            for row in self._database.query(
                AREA_SQL, (end.isoformat(), start.isoformat(), property_code, property_code)
            )
        }
        found = [
            DensityRow(
                property_code=item.property_code,
                billed_cents=item.billed_cents,
                area_milli_sqm=area.get(item.property_code, 0),
            )
            for item in mix
        ]
        return sorted(found, key=lambda row: (-row.per_sqm_cents, row.property_code))
