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
from leasewright.service.reports import ReportService
from leasewright.wiring import AuditedComponent

SCHEDULED_SQL = (
    "SELECT DISTINCT l.code FROM lease_escalations e JOIN tenancies l ON l.id=e.lease_id "
    "WHERE e.effective_date BETWEEN ? AND l.through_date"
)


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
        running = ReportService(self._database, self._audit).rent_roll(
            as_of=as_of, property_code=property_code
        )
        scheduled = {
            row["code"] for row in self._database.query(SCHEDULED_SQL, (as_of.isoformat(),))
        }
        gaps = [
            GapRow(
                row.lease_code,
                row.tenant,
                row.property_code,
                row.unit_code,
                row.rent_cents,
                row.end_date,
            )
            for row in running
            if row.lease_code not in scheduled
        ]
        total = GapTotal(
            leases=len(running),
            flat_leases=len(gaps),
            rent_cents=sum(row.rent_cents for row in running),
            flat_rent_cents=sum(item.rent_cents for item in gaps),
        )
        return sorted(gaps, key=lambda item: (-item.rent_cents, item.lease_code)), total
