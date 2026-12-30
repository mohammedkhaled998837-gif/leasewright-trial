"""Rent per unit of area, against the rest of the property.

A rent keyed with a stray zero, or an area keyed in the wrong unit, shows up here and nowhere else:
the rent is a plausible number on its own and only the ratio to its neighbours is wrong. The report
compares each running lease's rent per square metre with the property's average and names the ones
that sit far from it.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

PER_AREA_SQL = (
    "WITH let AS (SELECT l.code AS lease_code, p.code AS property_code, u.code AS unit_code, "
    "u.area_milli_sqm, l.base_rent_cents, "
    "l.base_rent_cents * 1000.0 / u.area_milli_sqm AS per_sqm "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.status IN ('active', 'holdover')), "
    "avgd AS (SELECT property_code, avg(per_sqm) AS avg_per_sqm FROM let GROUP BY property_code) "
    "SELECT let.lease_code, let.property_code, let.unit_code, let.area_milli_sqm, "
    "let.base_rent_cents, let.per_sqm, avgd.avg_per_sqm, "
    "let.per_sqm / avgd.avg_per_sqm AS ratio "
    "FROM let JOIN avgd ON avgd.property_code = let.property_code "
    "WHERE let.per_sqm > avgd.avg_per_sqm * 2 OR let.per_sqm < avgd.avg_per_sqm / 2 "
    "ORDER BY abs(let.per_sqm - avgd.avg_per_sqm) DESC"
)


@dataclass(frozen=True)
class PerAreaRow:
    """One running lease whose rent per square metre sits far from its property's average."""

    lease_code: str
    property_code: str
    unit_code: str
    area_milli_sqm: int
    rent_cents: Cents
    per_sqm_cents: int
    property_per_sqm_cents: int
    ratio_milli: int


@dataclass(frozen=True)
class PerAreaTotal:
    """How many leases were compared, how many sit far out, and the widest ratio."""

    compared: int
    outliers: int
    widest_milli: int


class RentPerAreaService(AuditedComponent):
    """One query over the running leases, compared against the property average."""

    def rows(self) -> tuple[list[PerAreaRow], PerAreaTotal]:
        found = self._database.query(PER_AREA_SQL)
        rows = [
            PerAreaRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                unit_code=str(row["unit_code"]),
                area_milli_sqm=int(row["area_milli_sqm"]),
                rent_cents=int(row["base_rent_cents"]),
                per_sqm_cents=round(float(row["per_sqm"])),
                property_per_sqm_cents=round(float(row["avg_per_sqm"])),
                ratio_milli=round(float(row["ratio"]) * 1000),
            )
            for row in found
        ]
        compared = int(
            self._database.scalar(
                "SELECT count(*) FROM leases WHERE status IN ('active', 'holdover')"
            )
            or 0
        )
        widest = max(
            (max(row.ratio_milli, 1000000 // max(row.ratio_milli, 1)) for row in rows), default=1000
        )
        total = PerAreaTotal(compared=compared, outliers=len(rows), widest_milli=widest)
        return rows, total
