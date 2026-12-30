"""The cost a CAM pool states against the cost it put on the tenants.

A pool is two records: the total the property spent, and the allocations that hand it to the
tenants. The gap between them is the share the owner kept, which is right when a unit stood empty
and wrong when it is the whole pool.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

ALLOCATED_SQL = (
    "SELECT cp.id, cp.name, cp.fiscal_year, cp.status, cp.total_cents, p.code AS property_code, "
    "COALESCE((SELECT sum(ca.amount_cents) FROM cam_allocations ca "
    "WHERE ca.pool_id = cp.id), 0) AS allocated_cents, "
    "(SELECT count(*) FROM cam_allocations ca WHERE ca.pool_id = cp.id) AS tenants "
    "FROM cam_pools cp JOIN properties p ON p.id = cp.property_id "
    "WHERE cp.fiscal_year <= ? "
    "ORDER BY cp.fiscal_year DESC, p.code, cp.name"
)


@dataclass(frozen=True)
class CamAllocatedRow:
    """One pool, what it states and what it put on the tenants."""

    pool_id: int
    name: str
    property_code: str
    fiscal_year: int
    status: str
    total_cents: Cents
    allocated_cents: Cents
    tenants: int

    @property
    def owner_cents(self) -> Cents:
        """The part of the pool no tenant was charged, which the owner carries."""
        return self.total_cents - self.allocated_cents

    @property
    def is_fully_allocated(self) -> bool:
        return self.allocated_cents == self.total_cents

    @property
    def is_unallocated(self) -> bool:
        """A pool with a cost and no allocation at all has not been spread yet."""
        return self.tenants == 0 and self.total_cents > 0


@dataclass(frozen=True)
class CamAllocatedTotal:
    """How many pools were looked at, and what the owner is carrying across them."""

    pools: int
    unallocated: int
    owner_cents: Cents


class CamAllocatedService(AuditedComponent):
    """One query over the pools and the allocations against them."""

    def rows(self, *, as_of: date) -> tuple[list[CamAllocatedRow], CamAllocatedTotal]:
        found = self._database.query(ALLOCATED_SQL, (as_of.year,))
        rows = [
            CamAllocatedRow(
                pool_id=int(row["id"]),
                name=str(row["name"]),
                property_code=str(row["property_code"]),
                fiscal_year=int(row["fiscal_year"]),
                status=str(row["status"]),
                total_cents=int(row["total_cents"]),
                allocated_cents=int(row["allocated_cents"]),
                tenants=int(row["tenants"]),
            )
            for row in found
        ]
        total = CamAllocatedTotal(
            pools=len(rows),
            unallocated=sum(1 for row in rows if row.is_unallocated),
            owner_cents=sum(row.owner_cents for row in rows),
        )
        return sorted(rows, key=lambda row: (-row.owner_cents, row.pool_id)), total
