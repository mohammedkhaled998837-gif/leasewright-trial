"""Which running leases have no rent step ahead of them, which is rent nobody will review.

The escalation calendar lists the steps that are scheduled. A lease with nothing scheduled reads the
same as one that was reviewed and left flat, and the two are not the same: the first will hold its
rent until it ends. This lists the running leases with no step on or after a day, and the rent that
will not move while they run.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, pt.legal_name AS tenant, "
    "p.code AS property_code, u.code AS unit_code, l.base_rent_cents, l.end_date "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)

SCHEDULED_SQL = "SELECT DISTINCT lease_id FROM lease_escalations WHERE effective_date >= ?"


@dataclass(frozen=True)
class GapRow:
    """One running lease with no step ahead of it and the rent that will not move."""

    lease_code: str
    tenant: str
    property_code: str
    unit_code: str
    rent_cents: Cents
    ends_on: date | None


@dataclass(frozen=True)
class GapTotal:
    """The roll and how much of its rent has no step ahead."""

    leases: int
    flat_leases: int
    rent_cents: Cents
    flat_rent_cents: Cents

    @property
    def flat_bp(self) -> int:
        if self.rent_cents <= 0:
            return 0
        return self.flat_rent_cents * 10_000 // self.rent_cents


class EscalationGapService(AuditedComponent):
    """Two queries: the running roll and the leases with a step ahead of them."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[GapRow], GapTotal]:
        day = as_of.isoformat()
        running = self._database.query(RUNNING_SQL, (day, day, property_code, property_code))
        scheduled = {int(row["lease_id"]) for row in self._database.query(SCHEDULED_SQL, (day,))}
        gaps = [
            GapRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                unit_code=row["unit_code"],
                rent_cents=int(row["base_rent_cents"]),
                ends_on=None
                if row["end_date"] is None
                else date.fromisoformat(str(row["end_date"])),
            )
            for row in running
            if int(row["lease_id"]) not in scheduled
        ]
        total = GapTotal(
            leases=len(running),
            flat_leases=len(gaps),
            rent_cents=sum(int(row["base_rent_cents"]) for row in running),
            flat_rent_cents=sum(item.rent_cents for item in gaps),
        )
        return sorted(gaps, key=lambda item: (-item.rent_cents, item.lease_code)), total
