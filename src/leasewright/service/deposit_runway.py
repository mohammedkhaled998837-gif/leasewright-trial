"""How many months of rent the deposits held would cover, which is the security the roll carries.

The deposit reports say what is held and what should be. None of them says what that money is worth
against the rent it secures: a million held against a roll of ten million a month is a different
position from the same million against two million. This divides the held deposits by the monthly
rent of the running leases, so the cover is a number of months the office can set a policy against.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.store.deposits import DepositStore
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000

RENT_SQL = (
    "SELECT COALESCE(sum(l.base_rent_cents), 0) AS rent, count(*) AS leases "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?)"
)


@dataclass(frozen=True)
class Runway:
    """The deposits held against the monthly rent they secure."""

    held_cents: Cents
    rent_cents: Cents
    leases: int
    deposits_held: int

    @property
    def months_bp(self) -> int:
        """How many months of the roll's rent the deposits would cover, in hundredths of a month."""
        if self.rent_cents <= 0:
            return 0
        return self.held_cents * BASIS_POINTS // self.rent_cents


class DepositRunwayService(AuditedComponent):
    """Two numbers the product already holds, read against each other."""

    def build(self, *, as_of: date, property_code: str | None = None) -> Runway:
        balances = DepositStore(self._database, self._audit).balances()
        held = [amount for _, _, amount in balances if amount > 0]
        found = self._database.query(
            RENT_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        )
        row = found[0]
        return Runway(
            held_cents=sum(held),
            rent_cents=int(row["rent"]),
            leases=int(row["leases"]),
            deposits_held=len(held),
        )
