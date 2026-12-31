"""Billing the year's CAM as it goes, out of the budget the owner set.

The year-end reconciliation compares what each lease was billed with what its share of the
actual cost turned out to be, so the billing it compares against has to be a real monthly
figure derived from the budget - not a number typed twelve times. This is that figure: the
pool's budget over twelve, split the way the pool is split, one charge per lease for the month.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import month_start
from leasewright.domain.cam import Participant, compute_allocation
from leasewright.errors import RuleViolation
from leasewright.models.enums import AllocationBasis
from leasewright.store.cam import CamPoolStore
from leasewright.wiring import AuditedComponent

MONTHS_IN_YEAR = 12


@dataclass(frozen=True)
class CamEstimateRow:
    """One lease's share of one month's budget."""

    lease_id: int
    lease_code: str
    share_bp: int
    estimate_cents: int


class CamEstimateService(AuditedComponent):
    def monthly(
        self, *, pool_id: int, month: date, basis: AllocationBasis | None = None
    ) -> list[CamEstimateRow]:
        """The month's estimate per lease in force, split on the selected basis."""
        pool = CamPoolStore(self._database, self._audit).get(pool_id)
        if pool.budget_cents is None:
            raise RuleViolation(
                f"pool {pool.name} carries no budget, so there is no estimate to bill",
                pool=pool.name,
            )
        start = month_start(month)
        rows = self._database.query(
            "SELECT l.id, l.code, u.area_milli_sqm FROM tenancies l "
            "JOIN units u ON u.id = l.unit_id "
            "WHERE u.property_id = ? AND ? BETWEEN l.start_date AND l.through_date "
            "ORDER BY l.code",
            (pool.property_id, start.isoformat()),
        )
        if not rows:
            return []
        monthly_budget = pool.budget_cents // MONTHS_IN_YEAR
        participants = [
            Participant(int(row["id"]), area_milli_sqm=int(row["area_milli_sqm"])) for row in rows
        ]
        codes = {int(row["id"]): str(row["code"]) for row in rows}
        allocation = compute_allocation(
            monthly_budget,
            participants,
            basis=basis or CamPoolStore(self._database, self._audit).default_basis(),
        )
        return [
            CamEstimateRow(
                lease_id=item.lease_id,
                lease_code=codes[item.lease_id],
                share_bp=item.share_bp,
                estimate_cents=item.amount_cents,
            )
            for item in allocation.allocations
        ]
