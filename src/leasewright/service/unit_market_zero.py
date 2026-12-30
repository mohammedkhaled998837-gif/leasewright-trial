"""Units with no market rent on them.

A market rent is what the space would let for. A unit carrying zero cannot be priced against the
roll, so every comparison that reads it - under-rent, renewal uplift, vacancy cost - quietly reads
nothing, and the unit looks like the best value on the property.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

ZERO_MARKET_SQL = (
    "SELECT u.code AS unit_code, p.code AS property_code, u.status, u.area_milli_sqm, "
    "u.market_rent_cents "
    "FROM units u JOIN properties p ON p.id = u.property_id "
    "WHERE u.market_rent_cents = 0 "
    "ORDER BY p.code, u.code"
)


@dataclass(frozen=True)
class ZeroMarketRow:
    """One unit with no market rent to compare against."""

    unit_code: str
    property_code: str
    status: str
    area_milli_sqm: int


@dataclass(frozen=True)
class ZeroMarketTotal:
    """How many units carry no market rent."""

    units: int


class UnitMarketZeroService(AuditedComponent):
    """One query over the units whose market rent is zero."""

    def rows(self, *, as_of: date) -> tuple[list[ZeroMarketRow], ZeroMarketTotal]:
        found = self._database.query(ZERO_MARKET_SQL)
        rows = [
            ZeroMarketRow(
                unit_code=str(row["unit_code"]),
                property_code=str(row["property_code"]),
                status=str(row["status"]),
                area_milli_sqm=int(row["area_milli_sqm"]),
            )
            for row in found
        ]
        return rows, ZeroMarketTotal(units=len(rows))
