"""CAM allocations to leases that had already ended in the year they were spread for.

A pool spreads the year's cost over the leases that occupied the property. A lease that ended
before the year did still carries a share here, which means the space it left is being charged to
a tenant who is gone and the current tenant is carrying less than the space they use.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

COVER_SQL = (
    "SELECT cp.id AS pool_id, cp.name, cp.fiscal_year, l.code AS lease_code, "
    "ca.amount_cents, l.end_date, l.terminated_on "
    "FROM cam_allocations ca JOIN cam_pools cp ON cp.id = ca.pool_id "
    "JOIN leases l ON l.id = ca.lease_id "
    "WHERE ((l.terminated_on IS NOT NULL AND l.terminated_on < ?) "
    "OR (l.terminated_on IS NULL AND l.end_date IS NOT NULL AND l.end_date < ?)) "
    "ORDER BY cp.fiscal_year DESC, cp.name, l.code"
)


@dataclass(frozen=True)
class CamLeaseCoverRow:
    """One allocation to a lease that ended before the pool year closed."""

    pool_id: int
    name: str
    fiscal_year: int
    lease_code: str
    amount_cents: Cents
    ended_on: date

    def months_gone(self, year_end: date) -> int:
        """How many months of the pool year the tenant was not there for."""
        return max(
            (year_end.year - self.ended_on.year) * 12 + year_end.month - self.ended_on.month, 0
        )


@dataclass(frozen=True)
class CamLeaseCoverTotal:
    """How many allocations sit on an ended lease and what they are worth."""

    allocations: int
    amount_cents: Cents


class CamLeaseCoverService(AuditedComponent):
    """One query over the allocations and the day their lease ended."""

    def rows(self, *, as_of: date) -> tuple[list[CamLeaseCoverRow], CamLeaseCoverTotal]:
        year_end = f"{as_of.year}-12-31"
        found = self._database.query(COVER_SQL, (year_end, year_end))
        rows = [
            CamLeaseCoverRow(
                pool_id=int(row["pool_id"]),
                name=str(row["name"]),
                fiscal_year=int(row["fiscal_year"]),
                lease_code=str(row["lease_code"]),
                amount_cents=int(row["amount_cents"]),
                ended_on=date.fromisoformat(str(row["terminated_on"] or row["end_date"])),
            )
            for row in found
        ]
        total = CamLeaseCoverTotal(
            allocations=len(rows),
            amount_cents=sum(row.amount_cents for row in rows),
        )
        return sorted(rows, key=lambda row: (-row.amount_cents, row.lease_code)), total
