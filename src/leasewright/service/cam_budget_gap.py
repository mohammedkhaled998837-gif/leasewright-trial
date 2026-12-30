"""The budget a CAM pool was set against the cost it ended up carrying.

A pool is budgeted before the year and spent during it. Where the total runs past the budget the
tenants are billed more than the owner told them to expect, and where it lands far under it the
budget was never the real number.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

BUDGET_SQL = (
    "SELECT cp.id, cp.name, cp.fiscal_year, cp.total_cents, cp.budget_cents, "
    "p.code AS property_code "
    "FROM cam_pools cp JOIN properties p ON p.id = cp.property_id "
    "WHERE cp.budget_cents IS NOT NULL AND cp.fiscal_year <= ? "
    "ORDER BY cp.fiscal_year DESC, p.code, cp.name"
)


@dataclass(frozen=True)
class CamBudgetRow:
    """One pool, the budget it was set against and the cost it carries."""

    pool_id: int
    name: str
    property_code: str
    fiscal_year: int
    budget_cents: Cents
    total_cents: Cents

    @property
    def variance_cents(self) -> Cents:
        """What the pool costs beyond its budget, negative when it came in under."""
        return self.total_cents - self.budget_cents

    @property
    def is_over(self) -> bool:
        return self.variance_cents > 0

    @property
    def over_bp(self) -> int:
        """How far over budget the pool ran, in basis points of the budget."""
        if self.budget_cents <= 0:
            return 0
        return int(self.variance_cents * 10_000 / self.budget_cents)


@dataclass(frozen=True)
class CamBudgetTotal:
    """How many pools carry a budget, how many ran over, and what the overspend adds to."""

    pools: int
    over: int
    over_cents: Cents


class CamBudgetGapService(AuditedComponent):
    """One query over the pools that were budgeted."""

    def rows(self, *, as_of: date) -> tuple[list[CamBudgetRow], CamBudgetTotal]:
        found = self._database.query(BUDGET_SQL, (as_of.year,))
        rows = [
            CamBudgetRow(
                pool_id=int(row["id"]),
                name=str(row["name"]),
                property_code=str(row["property_code"]),
                fiscal_year=int(row["fiscal_year"]),
                budget_cents=int(row["budget_cents"]),
                total_cents=int(row["total_cents"]),
            )
            for row in found
        ]
        total = CamBudgetTotal(
            pools=len(rows),
            over=sum(1 for row in rows if row.is_over),
            over_cents=sum(row.variance_cents for row in rows if row.is_over),
        )
        return sorted(rows, key=lambda row: (-row.variance_cents, row.pool_id)), total
