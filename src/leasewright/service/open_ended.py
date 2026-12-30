"""Running leases with no end date.

An open ended lease is a tenancy with no expiry to plan a renewal or a re-let around. Some are
deliberate - a rolling warehouse agreement - but most are a date nobody entered, and the renewal
pipeline, the expiry ladder and the holdover report all read nothing for them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

OPEN_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, pt.legal_name AS tenant, "
    "l.start_date, l.base_rent_cents, l.notice_days "
    "FROM leases l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.end_date IS NULL AND l.start_date <= ? "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class OpenEndedRow:
    """One running lease that never ends on its own."""

    lease_code: str
    property_code: str
    tenant: str
    start_date: date
    rent_cents: Cents
    notice_days: int


@dataclass(frozen=True)
class OpenEndedTotal:
    """How many running leases there are, how many are open ended, and what they bill."""

    leases: int
    open_ended: int
    rent_cents: Cents


class OpenEndedService(AuditedComponent):
    """One query over the running leases that carry no end date."""

    def rows(self, *, as_of: date) -> tuple[list[OpenEndedRow], OpenEndedTotal]:
        found = self._database.query(OPEN_SQL, (as_of.isoformat(),))
        rows = [
            OpenEndedRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                tenant=str(row["tenant"]),
                start_date=date.fromisoformat(str(row["start_date"])),
                rent_cents=int(row["base_rent_cents"]),
                notice_days=int(row["notice_days"]),
            )
            for row in found
        ]
        running = int(self._database.scalar("SELECT count(*) FROM leases") or 0)
        total = OpenEndedTotal(
            leases=running,
            open_ended=len(rows),
            rent_cents=sum(row.rent_cents for row in rows),
        )
        return rows, total
