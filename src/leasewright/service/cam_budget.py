"""A CAM pool against the budget it was set: what the year was expected to cost.

The budget is where the tenants' estimates come from and what the year-end reconciliation is
measured against, so the question the owner asks in October - are we over, and by how much -
has no answer without it. A pool with no budget reports no variance rather than a zero one: an
unknown is not a hundred per cent overspend.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class CamBudgetRow:
    """One pool: budgeted, actual, and the gap in money and in basis points."""

    pool_id: int
    name: str
    status: str
    budget_cents: int | None
    actual_cents: int
    variance_cents: int | None
    variance_bp: int | None


class CamBudgetService(AuditedComponent):
    def variance(self, *, property_code: str, fiscal_year: int) -> list[CamBudgetRow]:
        rows = self._database.query(
            "SELECT p.id, p.name, p.status, p.budget_cents, p.total_cents "
            "FROM cam_pools p JOIN properties pr ON pr.id = p.property_id "
            "WHERE pr.code = ? AND p.fiscal_year = ? ORDER BY p.name",
            (property_code, fiscal_year),
        )
        result: list[CamBudgetRow] = []
        for row in rows:
            budget = None if row["budget_cents"] is None else int(row["budget_cents"])
            actual = int(row["total_cents"])
            # Variance is budget less actual: negative means the year cost more than planned.
            variance = None if budget is None else budget - actual
            basis_points = (
                None
                if budget in (None, 0) or variance is None
                else round(10_000 * variance / budget)
            )
            result.append(
                CamBudgetRow(
                    pool_id=int(row["id"]),
                    name=row["name"],
                    status=row["status"],
                    budget_cents=budget,
                    actual_cents=actual,
                    variance_cents=variance,
                    variance_bp=basis_points,
                )
            )
        return result
