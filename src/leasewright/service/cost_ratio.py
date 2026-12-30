"""How much cost rides on each lease's rent, which is what a lease actually earns the office.

A lease that bills a large rent and a large service charge looks strong on the rent alone. What the
office keeps is the rent after the cost recovered through it, and two leases on the same rent can
carry very different cost. This states the non-rent cost as a share of the rent for each lease, so a
heavy lease can be seen for what it is.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.lease_costs import LeaseCostRow, LeaseCostService
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000


@dataclass(frozen=True)
class RatioRow:
    """One lease's rent and the cost that rides on it."""

    lease_code: str
    tenant: str
    property_code: str
    rent_cents: Cents
    cost_cents: Cents

    @property
    def ratio_bp(self) -> int:
        """The non-rent cost as a share of the rent, in basis points."""
        if self.rent_cents <= 0:
            return 0
        return self.cost_cents * BASIS_POINTS // self.rent_cents


@dataclass(frozen=True)
class RatioByProperty:
    """One property's rent and the cost riding on it."""

    property_code: str
    leases: int
    rent_cents: Cents
    cost_cents: Cents

    @property
    def ratio_bp(self) -> int:
        if self.rent_cents <= 0:
            return 0
        return self.cost_cents * BASIS_POINTS // self.rent_cents


def cost_of(row: LeaseCostRow) -> Cents:
    """What the lease billed beyond its rent and the tax on it."""
    return max(row.billed_cents - row.rent_cents - row.tax_cents, 0)


def build(rows: list[LeaseCostRow]) -> list[RatioRow]:
    """The ratio per lease, the heaviest cost against the rent first."""
    found = [
        RatioRow(
            lease_code=row.lease_code,
            tenant=row.tenant,
            property_code=row.property_code,
            rent_cents=row.rent_cents,
            cost_cents=cost_of(row),
        )
        for row in rows
    ]
    return sorted(found, key=lambda item: (-item.ratio_bp, item.lease_code))


def by_property(rows: list[RatioRow]) -> list[RatioByProperty]:
    """The ratio added up per property, the heaviest first."""
    grouped: dict[str, list[RatioRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    found = [
        RatioByProperty(
            property_code=property_code,
            leases=len(items),
            rent_cents=sum(item.rent_cents for item in items),
            cost_cents=sum(item.cost_cents for item in items),
        )
        for property_code, items in grouped.items()
    ]
    return sorted(found, key=lambda item: (-item.ratio_bp, item.property_code))


class CostRatioService(AuditedComponent):
    """The cost report the product already builds, stated as a share of the rent."""

    def rows(
        self, *, from_date: date, to_date: date, property_code: str | None = None
    ) -> list[RatioRow]:
        costs = LeaseCostService(self._database, self._audit).rows(
            from_date=from_date, to_date=to_date, property_code=property_code
        )
        return build(costs)
