"""The deposit the lease promises against the deposit the ledger actually holds.

The lease says how much security the tenant owes. The ledger says how much the office has taken.
Between the two is money nobody has asked for, or a tenant who paid more than the file says, and
neither shows in a deposit report that reads only one of the two.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

GAP_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, pt.legal_name AS tenant, "
    "l.deposit_cents AS stated_cents, "
    "COALESCE((SELECT sum(dm.amount_cents) FROM deposit_movements dm "
    "WHERE dm.lease_id = l.id AND dm.kind = 'held' AND dm.occurred_on <= ?), 0) "
    "- COALESCE((SELECT sum(dm.amount_cents) FROM deposit_movements dm "
    "WHERE dm.lease_id = l.id AND dm.kind IN ('deduction', 'refund') "
    "AND dm.occurred_on <= ?), 0) AS held_cents "
    "FROM leases l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover', 'terminated') AND l.start_date <= ? "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class DepositHoldRow:
    """One lease, the deposit it promises and the deposit the ledger holds."""

    lease_code: str
    property_code: str
    tenant: str
    stated_cents: Cents
    held_cents: Cents

    @property
    def gap_cents(self) -> Cents:
        """What the lease asks for that the ledger has not taken, negative when over-held."""
        return self.stated_cents - self.held_cents

    @property
    def is_short(self) -> bool:
        return self.gap_cents > 0

    @property
    def is_over(self) -> bool:
        return self.gap_cents < 0


@dataclass(frozen=True)
class DepositHoldTotal:
    """How many leases were looked at, and what the shortfall and the excess add to."""

    leases: int
    short: int
    short_cents: Cents
    over_cents: Cents


class DepositHoldGapService(AuditedComponent):
    """One query over the lease's own figure and the movements against it."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[DepositHoldRow], DepositHoldTotal]:
        day = as_of.isoformat()
        found = self._database.query(GAP_SQL, (day, day, day))
        rows = [
            DepositHoldRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                tenant=str(row["tenant"]),
                stated_cents=int(row["stated_cents"]),
                held_cents=int(row["held_cents"]),
            )
            for row in found
        ]
        if property_code is not None:
            rows = [row for row in rows if row.property_code == property_code]
        total = DepositHoldTotal(
            leases=len(rows),
            short=sum(1 for row in rows if row.is_short),
            short_cents=sum(row.gap_cents for row in rows if row.is_short),
            over_cents=sum(-row.gap_cents for row in rows if row.is_over),
        )
        return sorted(rows, key=lambda row: (-row.gap_cents, row.lease_code)), total
