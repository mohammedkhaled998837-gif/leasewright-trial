"""How much of the roll is carried by tenants the office already has a concern about.

The scorecard flags a tenant on arrears, lateness, thin cover or uncovered money, and each flag is
about that tenant. None of it says what the flagged tenants carry of the roll, which is the number a
board asks for: a fifth of the rent held by tenants already in arrears is a different position from
the same flags on tenants carrying a fiftieth. This weighs every running lease by the tenant's
concern count.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.scorecard import ScorecardRow, ScorecardService
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000


@dataclass(frozen=True)
class RiskRow:
    """One tenant on the roll, its rent and how many views flag it."""

    tenant: str
    rent_cents: Cents
    concerns: int

    @property
    def is_flagged(self) -> bool:
        return self.concerns > 0


@dataclass(frozen=True)
class RiskTotal:
    """The roll, the rent behind flagged tenants and the share it carries."""

    rent_cents: Cents
    flagged_rent_cents: Cents
    flagged_tenants: int
    tenants: int

    @property
    def flagged_bp(self) -> int:
        if self.rent_cents <= 0:
            return 0
        return self.flagged_rent_cents * BASIS_POINTS // self.rent_cents


class RentAtRiskService(AuditedComponent):
    """The scorecard's flags read against the rent each tenant carries."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[RiskRow]:
        card = ScorecardService(self._database, self._audit).rows(
            as_of=as_of, from_date=as_of, to_date=as_of, property_code=property_code
        )
        return self._weigh(card)

    def _weigh(self, card: list[ScorecardRow]) -> list[RiskRow]:
        """One line per tenant, with the rent the roll carries for it."""
        rent = self._rent_by_tenant()
        found = [
            RiskRow(
                tenant=row.tenant,
                rent_cents=rent.get(row.tenant, 0),
                concerns=row.concerns,
            )
            for row in card
        ]
        return sorted(found, key=lambda item: (-item.concerns, -item.rent_cents, item.tenant))

    def _rent_by_tenant(self) -> dict[str, Cents]:
        rows = self._database.query(
            "SELECT pt.legal_name AS tenant, COALESCE(sum(l.base_rent_cents), 0) AS rent "
            "FROM leases l JOIN parties pt ON pt.id = l.party_id "
            "WHERE l.status IN ('active', 'holdover') GROUP BY pt.legal_name"
        )
        return {row["tenant"]: int(row["rent"]) for row in rows}

    def total(self, rows: list[RiskRow]) -> RiskTotal:
        return RiskTotal(
            rent_cents=sum(row.rent_cents for row in rows),
            flagged_rent_cents=sum(row.rent_cents for row in rows if row.is_flagged),
            flagged_tenants=sum(1 for row in rows if row.is_flagged),
            tenants=len(rows),
        )
