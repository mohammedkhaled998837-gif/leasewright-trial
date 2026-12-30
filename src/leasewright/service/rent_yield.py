"""What a lease earns per square metre, which is the only way two units of different size compare.

Rent on its own says nothing about whether a unit is let well: a 60 sqm unit at 900 and a 200 sqm
unit at 2,400 are not the same deal per square metre. The office prices both against the market
rent on the unit, and the gap per square metre is the number a letting decision turns on.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

YIELD_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "u.code AS unit_code, u.area_milli_sqm, u.market_rent_cents, l.base_rent_cents "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)

MONTHS_A_YEAR = 12
BASIS_POINTS = 10_000


@dataclass(frozen=True)
class YieldRow:
    """One running lease priced per square metre a year, beside what the unit asks."""

    lease_code: str
    tenant: str
    property_code: str
    unit_code: str
    area_milli_sqm: int
    rent_cents: Cents
    market_rent_cents: Cents

    @property
    def area_sqm(self) -> float:
        return self.area_milli_sqm / 1000

    @property
    def rent_per_sqm_cents(self) -> Cents:
        """What the lease earns a square metre a year, in cents."""
        return self.rent_cents * MONTHS_A_YEAR * 1000 // self.area_milli_sqm

    @property
    def market_per_sqm_cents(self) -> Cents:
        """What the unit's market rent asks a square metre a year, in cents."""
        return self.market_rent_cents * MONTHS_A_YEAR * 1000 // self.area_milli_sqm

    @property
    def gap_bp(self) -> int:
        """How far the lease sits from the market, in basis points of the market rate."""
        market = self.market_per_sqm_cents
        if market <= 0:
            return 0
        return (self.rent_per_sqm_cents - market) * BASIS_POINTS // market


@dataclass(frozen=True)
class YieldTotal:
    """The whole roll priced per square metre: the area let and what it earns a year."""

    area_milli_sqm: int
    leases: int
    rent_cents: Cents
    market_rent_cents: Cents

    @property
    def rent_per_sqm_cents(self) -> Cents:
        if self.area_milli_sqm <= 0:
            return 0
        return self.rent_cents * MONTHS_A_YEAR * 1000 // self.area_milli_sqm

    @property
    def market_per_sqm_cents(self) -> Cents:
        if self.area_milli_sqm <= 0:
            return 0
        return self.market_rent_cents * MONTHS_A_YEAR * 1000 // self.area_milli_sqm

    @property
    def gap_bp(self) -> int:
        market = self.market_per_sqm_cents
        if market <= 0:
            return 0
        return (self.rent_per_sqm_cents - market) * BASIS_POINTS // market


class RentYieldService(AuditedComponent):
    """One query over the running roll, priced per square metre in Python."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[YieldRow]:
        found = self._database.query(
            YIELD_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        )
        return [
            YieldRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                unit_code=row["unit_code"],
                area_milli_sqm=int(row["area_milli_sqm"]),
                rent_cents=int(row["base_rent_cents"]),
                market_rent_cents=int(row["market_rent_cents"]),
            )
            for row in found
        ]

    def totals(self, rows: list[YieldRow]) -> YieldTotal:
        """The roll's area and rent together, so the portfolio rate is not an average of rates."""
        return YieldTotal(
            area_milli_sqm=sum(row.area_milli_sqm for row in rows),
            leases=len(rows),
            rent_cents=sum(row.rent_cents for row in rows),
            market_rent_cents=sum(row.market_rent_cents for row in rows),
        )
