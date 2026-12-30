"""A property's CAM year: every pool, what it billed and what is still open.

A manager closing a fiscal year asks about the property, not one pool at a time: which
pools exist for the year, how much of each has actually reached the tenants, and whether
anything is still open. That answer spans the pools, so it cannot be read off any single
`cam show`.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.service.cam_reconciliation import CamReconciliationService
from leasewright.store.cam import CamPoolStore
from leasewright.store.portfolio import PropertyStore
from leasewright.wiring import AuditedComponent


@dataclass(frozen=True)
class PoolYearRow:
    pool_id: int
    name: str
    status: str
    total_cents: int
    billed_cents: int
    true_up_cents: int
    open_cents: int


@dataclass(frozen=True)
class PropertyYear:
    property_code: str
    fiscal_year: int
    pools: tuple[PoolYearRow, ...]

    @property
    def total_cents(self) -> int:
        return sum(pool.total_cents for pool in self.pools)

    @property
    def billed_cents(self) -> int:
        return sum(pool.billed_cents for pool in self.pools)

    @property
    def open_cents(self) -> int:
        return sum(pool.open_cents for pool in self.pools)


class CamYearService(AuditedComponent):
    """Every CAM pool of one property in one fiscal year, priced against its billing."""

    def summary(self, *, property_code: str, fiscal_year: int) -> PropertyYear:
        property_record = PropertyStore(self._database, self._audit).by_code(property_code)
        pools = [
            pool
            for pool in CamPoolStore(self._database, self._audit).all(
                property_id=property_record.id
            )
            if pool.fiscal_year == fiscal_year
        ]
        rows: list[PoolYearRow] = []
        for pool in pools:
            if not CamPoolStore(self._database, self._audit).allocations(pool.id):
                rows.append(
                    PoolYearRow(
                        pool_id=pool.id,
                        name=pool.name,
                        status=pool.status.value,
                        total_cents=pool.total_cents,
                        billed_cents=0,
                        true_up_cents=0,
                        open_cents=pool.total_cents,
                    )
                )
                continue
            reconciliation = CamReconciliationService(self._database, self._audit).reconcile(
                pool.id
            )
            rows.append(
                PoolYearRow(
                    pool_id=pool.id,
                    name=pool.name,
                    status=pool.status.value,
                    total_cents=pool.total_cents,
                    billed_cents=reconciliation.billed_cents,
                    true_up_cents=reconciliation.true_up_cents,
                    open_cents=reconciliation.difference_cents,
                )
            )
        return PropertyYear(
            property_code=property_record.code,
            fiscal_year=fiscal_year,
            pools=tuple(sorted(rows, key=lambda row: row.name)),
        )
