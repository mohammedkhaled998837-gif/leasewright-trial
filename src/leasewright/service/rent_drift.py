"""The rent the lease states against the rent its charges actually bill.

The lease carries a base rent; the bill carries whatever the rent charges on that lease add up to.
When the two disagree the tenant is billed something other than what the file says, and the
difference is money every month until somebody notices.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

DRIFT_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, pt.legal_name AS tenant, "
    "l.base_rent_cents AS stated_cents, "
    "COALESCE((SELECT sum(lc.amount_cents) FROM lease_charges lc "
    "JOIN charge_codes cc ON cc.id = lc.charge_code_id "
    "WHERE lc.lease_id = l.id AND cc.kind = 'rent' AND lc.start_date <= ? "
    "AND (lc.end_date IS NULL OR lc.end_date >= ?)), 0) AS billed_cents "
    "FROM leases l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class RentDriftRow:
    """One running lease, the rent it states and the rent its charges bill."""

    lease_code: str
    property_code: str
    tenant: str
    stated_cents: Cents
    billed_cents: Cents

    @property
    def drift_cents(self) -> Cents:
        """What the charges bill beyond the file, negative when they bill less."""
        return self.billed_cents - self.stated_cents

    @property
    def is_drifted(self) -> bool:
        return self.drift_cents != 0


@dataclass(frozen=True)
class RentDriftTotal:
    """How many leases were looked at, how many drifted, and what the drift is worth."""

    leases: int
    drifted: int
    over_cents: Cents
    under_cents: Cents


class RentDriftService(AuditedComponent):
    """One query over the stated rent and the charges that bill it."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[RentDriftRow], RentDriftTotal]:
        day = as_of.isoformat()
        found = self._database.query(DRIFT_SQL, (day, day, day))
        rows = [
            RentDriftRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                tenant=str(row["tenant"]),
                stated_cents=int(row["stated_cents"]),
                billed_cents=int(row["billed_cents"]),
            )
            for row in found
        ]
        if property_code is not None:
            rows = [row for row in rows if row.property_code == property_code]
        total = RentDriftTotal(
            leases=len(rows),
            drifted=sum(1 for row in rows if row.is_drifted),
            over_cents=sum(row.drift_cents for row in rows if row.drift_cents > 0),
            under_cents=sum(-row.drift_cents for row in rows if row.drift_cents < 0),
        )
        return sorted(rows, key=lambda row: (-abs(row.drift_cents), row.lease_code)), total
