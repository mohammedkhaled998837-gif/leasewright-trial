"""The rent a running lease pays against the rent the unit could get.

The unit carries a market rent and the lease carries what the tenant pays. Where the two drift
apart the office is either leaving money on the table at renewal or holding a tenant above the
market, and neither shows in a rent roll that reads one number at a time.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.rent_schedule import RentScheduleService
from leasewright.wiring import AuditedComponent

MARKET_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, u.code AS unit_code, "
    "u.market_rent_cents, l.id AS lease_id, l.start_date, l.last_day AS "
    "end_date, l.base_rent_cents "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date AND u.market_rent_cents > 0 "
    "ORDER BY p.code, u.code, l.code"
)


@dataclass(frozen=True)
class RentMarketRow:
    """One running lease, what it pays and what the unit could get."""

    lease_code: str
    property_code: str
    unit_code: str
    rent_cents: Cents
    market_cents: Cents

    @property
    def gap_cents(self) -> Cents:
        """What the market rent is beyond what the tenant pays, negative when above it."""
        return self.market_cents - self.rent_cents

    @property
    def gap_bp(self) -> int:
        """The gap in basis points of the market rent, so units of different size compare."""
        if self.market_cents <= 0:
            return 0
        return int(self.gap_cents * 10_000 / self.market_cents)

    @property
    def is_under(self) -> bool:
        return self.gap_cents > 0


@dataclass(frozen=True)
class RentMarketTotal:
    """How many leases were compared, how many sit under the market and by how much a month."""

    leases: int
    under: int
    under_cents: Cents
    over_cents: Cents


class RentMarketService(AuditedComponent):
    """One query over the leases and the market rent on their units."""

    def rows(self, *, as_of: date) -> tuple[list[RentMarketRow], RentMarketTotal]:
        found = self._database.query(MARKET_SQL, (as_of.isoformat(),))
        rents = RentScheduleService(self._database, self._audit)
        rows = [
            RentMarketRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                unit_code=str(row["unit_code"]),
                rent_cents=rents.rent_in_force(row, as_of),
                market_cents=int(row["market_rent_cents"]),
            )
            for row in found
        ]
        total = RentMarketTotal(
            leases=len(rows),
            under=sum(1 for row in rows if row.is_under),
            under_cents=sum(row.gap_cents for row in rows if row.is_under),
            over_cents=sum(-row.gap_cents for row in rows if row.gap_cents < 0),
        )
        return sorted(rows, key=lambda row: (-row.gap_bp, row.lease_code)), total
