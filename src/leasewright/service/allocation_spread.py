"""How evenly a pool's cost lands on the tenants it is spread over.

A pool is allocated on area, and the same rate should land on every square metre. When it does not,
the allocation was made on something else or a lease was left out, and the tenant paying more per
square metre than its neighbour is the one who will notice. This states the spread of the per-square
metre cost across the leases in each pool.
"""

from __future__ import annotations

from dataclasses import dataclass

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

SPREAD_SQL = (
    "SELECT cp.id AS pool_id, cp.name AS pool_name, p.code AS property_code, "
    "cp.fiscal_year, u.area_milli_sqm, a.amount_cents "
    "FROM cam_allocations a JOIN cam_pools cp ON cp.id = a.pool_id "
    "JOIN leases l ON l.id = a.lease_id JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE (? IS NULL OR cp.fiscal_year = ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY cp.id, l.code"
)


@dataclass(frozen=True)
class SpreadRow:
    """One pool: the lowest and highest cost a square metre carries in it."""

    pool_id: int
    pool_name: str
    property_code: str
    fiscal_year: int
    leases: int
    lowest_per_sqm_cents: Cents
    highest_per_sqm_cents: Cents

    @property
    def spread_bp(self) -> int:
        """How far the highest rate sits above the lowest, in basis points of the lowest."""
        if self.lowest_per_sqm_cents <= 0:
            return 0
        gap = self.highest_per_sqm_cents - self.lowest_per_sqm_cents
        return gap * 10_000 // self.lowest_per_sqm_cents

    @property
    def is_even(self) -> bool:
        """An allocation on area lands the same rate on every square metre."""
        return self.highest_per_sqm_cents == self.lowest_per_sqm_cents


class AllocationSpreadService(AuditedComponent):
    """One query over the allocations, grouped per pool in Python."""

    def rows(
        self, *, fiscal_year: int | None = None, property_code: str | None = None
    ) -> list[SpreadRow]:
        year = None if fiscal_year is None else fiscal_year
        found = self._database.query(SPREAD_SQL, (year, year, property_code, property_code))
        grouped: dict[int, list[tuple[str, str, int, int, int]]] = {}
        for row in found:
            grouped.setdefault(int(row["pool_id"]), []).append(
                (
                    str(row["pool_name"]),
                    str(row["property_code"]),
                    int(row["fiscal_year"]),
                    int(row["area_milli_sqm"]),
                    int(row["amount_cents"]),
                )
            )
        spread: list[SpreadRow] = []
        for pool_id, items in grouped.items():
            rates = [amount * 1000 // area for _, _, _, area, amount in items if area > 0]
            if not rates:
                continue
            name, code, year_of_pool, _, _ = items[0]
            spread.append(
                SpreadRow(
                    pool_id=pool_id,
                    pool_name=name,
                    property_code=code,
                    fiscal_year=year_of_pool,
                    leases=len(items),
                    lowest_per_sqm_cents=min(rates),
                    highest_per_sqm_cents=max(rates),
                )
            )
        return sorted(spread, key=lambda row: (-row.spread_bp, row.pool_id))
