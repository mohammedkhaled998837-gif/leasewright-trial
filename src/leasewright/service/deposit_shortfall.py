"""How many days of rent the deposit shortfall is worth, which is uncovered exposure."

The deposit gap report states the money between what a lease asks and what is held. Money alone does
does not say how long that leaves the office uncovered when a tenant stops paying, and that is
policy is written in. This states the shortfall in days of the rent each lease carries.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.deposit_gap import DepositGapService
from leasewright.wiring import AuditedComponent

DAYS_A_MONTH = 30


@dataclass(frozen=True)
class ShortfallRow:
    """One lease's deposit shortfall and the days of rent it leaves uncovered."""

    lease_code: str
    tenant: str
    property_code: str
    agreed_cents: Cents
    held_cents: Cents
    rent_cents: Cents

    @property
    def shortfall_cents(self) -> Cents:
        return max(self.agreed_cents - self.held_cents, 0)

    @property
    def days_uncovered(self) -> int:
        """The days of rent the shortfall would have paid, at the lease's own rent."""
        if self.rent_cents <= 0:
            return 0
        return self.shortfall_cents * DAYS_A_MONTH // self.rent_cents


@dataclass(frozen=True)
class ShortfallTotal:
    """The roll's deposit shortfall and the days of rent it leaves uncovered."""

    leases: int
    short_cents: Cents
    rent_cents: Cents

    @property
    def days_uncovered(self) -> int:
        if self.rent_cents <= 0:
            return 0
        return self.short_cents * DAYS_A_MONTH // self.rent_cents


class DepositShortfallService(AuditedComponent):
    """The deposit gap the product already builds, stated in days of rent."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[ShortfallRow], ShortfallTotal]:
        gaps = DepositGapService(self._database, self._audit).rows(
            as_of=as_of, property_code=property_code
        )
        rents = {
            row["lease_code"]: int(row["base_rent_cents"])
            for row in self._database.query(
                "SELECT l.code AS lease_code, l.base_rent_cents FROM tenancies l "
                "WHERE ? BETWEEN l.start_date AND l.through_date",
                (as_of.isoformat(),),
            )
        }
        rows = [
            ShortfallRow(
                lease_code=gap.lease_code,
                tenant=gap.tenant,
                property_code=gap.property_code,
                agreed_cents=gap.agreed_cents,
                held_cents=gap.held_cents,
                rent_cents=rents.get(gap.lease_code, 0),
            )
            for gap in gaps
        ]
        total = ShortfallTotal(
            leases=len(rows),
            short_cents=sum(row.shortfall_cents for row in rows),
            rent_cents=sum(row.rent_cents for row in rows),
        )
        return sorted(rows, key=lambda row: (-row.days_uncovered, row.lease_code)), total
