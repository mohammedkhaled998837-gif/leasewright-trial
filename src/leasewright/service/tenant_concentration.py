"""How much of the roll one tenant carries, which is the risk a single departure creates.

A tenant count says nothing about exposure: twenty tenants where one carries a third of the rent is
a different portfolio from twenty that each carry a twentieth. This adds the running rent up per
tenant and states how much of the roll the largest ones carry, so a decision about one lease can be
read against what losing it would do to the whole.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000
TOP_SIZES = (1, 3, 5)

RUNNING_SQL = (
    "SELECT pt.legal_name AS tenant, l.code AS lease_code, l.base_rent_cents "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY pt.legal_name, l.code"
)


@dataclass(frozen=True)
class TenantShare:
    """One tenant's rent and the share of the roll it carries."""

    tenant: str
    leases: int
    rent_cents: Cents
    share_bp: int


@dataclass(frozen=True)
class ConcentrationTotal:
    """The roll's rent and how much of it the largest tenants carry."""

    tenants: int
    rent_cents: Cents
    top1_bp: int
    top3_bp: int
    top5_bp: int


def shares(rows: list[tuple[str, Cents]]) -> list[TenantShare]:
    """The running rent added up per tenant, the largest first."""
    grouped: dict[str, list[Cents]] = {}
    for tenant, rent in rows:
        grouped.setdefault(tenant, []).append(rent)
    total = sum(rent for rents in grouped.values() for rent in rents)
    found = [
        TenantShare(
            tenant=tenant,
            leases=len(rents),
            rent_cents=sum(rents),
            share_bp=0 if total <= 0 else sum(rents) * BASIS_POINTS // total,
        )
        for tenant, rents in grouped.items()
    ]
    return sorted(found, key=lambda item: (-item.rent_cents, item.tenant))


def concentrate(found: list[TenantShare], total_cents: Cents) -> ConcentrationTotal:
    """How much of the roll the largest one, three and five tenants carry."""
    ordered = sorted((item.rent_cents for item in found), reverse=True)

    def top_bp(size: int) -> int:
        if total_cents <= 0:
            return 0
        return sum(ordered[:size]) * BASIS_POINTS // total_cents

    return ConcentrationTotal(
        tenants=len(found),
        rent_cents=total_cents,
        top1_bp=top_bp(1),
        top3_bp=top_bp(3),
        top5_bp=top_bp(5),
    )


class TenantConcentrationService(AuditedComponent):
    """One query over the running roll, added up per tenant."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[tuple[str, Cents]]:
        found = self._database.query(
            RUNNING_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        )
        return [(row["tenant"], int(row["base_rent_cents"])) for row in found]

    def build(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[TenantShare], ConcentrationTotal]:
        rows = self.rows(as_of=as_of, property_code=property_code)
        found = shares(rows)
        total = sum(rent for _, rent in rows)
        return found, concentrate(found, total)
