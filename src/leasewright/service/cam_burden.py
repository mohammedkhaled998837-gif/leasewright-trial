"""What the shared cost asks of each tenant per square metre, which is what a tenant compares.

The recovery report says what share of a pool reached the tenants and what did not. It does not say
what the cost asks of any one of them, and a tenant deciding whether a service charge is fair
compares it per square metre, not as a share of a pool they cannot see. This states the allocated
shared cost per square metre for each lease in the pool year.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

BURDEN_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "u.code AS unit_code, u.area_milli_sqm, cp.fiscal_year, cp.name AS pool_name, "
    "a.amount_cents, a.share_bp "
    "FROM cam_allocations a JOIN cam_pools cp ON cp.id = a.pool_id "
    "JOIN leases l ON l.id = a.lease_id JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id JOIN parties pt ON pt.id = l.party_id "
    "WHERE (? IS NULL OR cp.fiscal_year = ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class BurdenRow:
    """One lease's share of one pool, priced per square metre of the unit."""

    lease_code: str
    tenant: str
    property_code: str
    unit_code: str
    area_milli_sqm: int
    fiscal_year: int
    pool_name: str
    amount_cents: Cents
    share_bp: int

    @property
    def per_sqm_cents(self) -> Cents:
        """What the shared cost asks a square metre for the year, in cents."""
        if self.area_milli_sqm <= 0:
            return 0
        return self.amount_cents * 1000 // self.area_milli_sqm


@dataclass(frozen=True)
class BurdenByProperty:
    """One property's shared cost and the area it was spread over."""

    property_code: str
    leases: int
    allocated_cents: Cents
    area_milli_sqm: int

    @property
    def per_sqm_cents(self) -> Cents:
        if self.area_milli_sqm <= 0:
            return 0
        return self.allocated_cents * 1000 // self.area_milli_sqm


def by_property(rows: list[BurdenRow]) -> list[BurdenByProperty]:
    """The burden added up per property, the heaviest per square metre first."""
    grouped: dict[str, list[BurdenRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    found = [
        BurdenByProperty(
            property_code=property_code,
            leases=len(items),
            allocated_cents=sum(item.amount_cents for item in items),
            area_milli_sqm=sum(item.area_milli_sqm for item in items),
        )
        for property_code, items in grouped.items()
    ]
    return sorted(found, key=lambda item: (-item.per_sqm_cents, item.property_code))


class CamBurdenService(AuditedComponent):
    """One query over the allocations the CAM service already wrote."""

    def rows(
        self, *, fiscal_year: int | None = None, property_code: str | None = None
    ) -> list[BurdenRow]:
        year = None if fiscal_year is None else fiscal_year
        found = self._database.query(BURDEN_SQL, (year, year, property_code, property_code))
        return [
            BurdenRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                unit_code=row["unit_code"],
                area_milli_sqm=int(row["area_milli_sqm"]),
                fiscal_year=int(row["fiscal_year"]),
                pool_name=row["pool_name"],
                amount_cents=int(row["amount_cents"]),
                share_bp=int(row["share_bp"]),
            )
            for row in found
        ]
