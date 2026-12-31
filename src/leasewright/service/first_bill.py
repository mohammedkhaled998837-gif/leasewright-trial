"""How long after a lease starts it is first billed, which is cash the office waits for.

A lease that starts in January and is first billed in March has given two months away, and nothing
measured it: the invoice is either there or not. This states the days between a lease starting
and the period its first invoice covers, per lease, so a letting that was never billed shows
becomes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

FIRST_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "l.start_date, l.base_rent_cents, min(i.period_start) AS first_period "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "LEFT JOIN documents i ON i.lease_id = l.id AND i.status != 'void' AND "
    "i.cam_pool_id IS NULL AND NOT i.is_percentage "
    "WHERE ? BETWEEN l.start_date AND l.through_date "
    "AND (? IS NULL OR p.code = ?) "
    "GROUP BY l.id "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class FirstBillRow:
    """One running lease and the days before its first invoice covers anything."""

    lease_code: str
    tenant: str
    property_code: str
    started_on: date
    first_period: date | None
    rent_cents: Cents

    @property
    def days(self) -> int:
        """Days from the start of the lease to the first period billed, zero when none was."""
        if self.first_period is None:
            return 0
        return (self.first_period - self.started_on).days

    @property
    def is_unbilled(self) -> bool:
        return self.first_period is None


@dataclass(frozen=True)
class FirstBillTotal:
    """The running leases, how many are unbilled and what the worst lag is."""

    leases: int
    unbilled: int
    worst_days: int
    unbilled_rent_cents: Cents


class FirstBillService(AuditedComponent):
    """One query over the running leases and their first invoice."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[FirstBillRow], FirstBillTotal]:
        day = as_of.isoformat()
        found = movements(
            self._database, FIRST_SQL, (day, property_code, property_code), through=as_of
        )
        rows = [
            FirstBillRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                started_on=date.fromisoformat(str(row["start_date"])),
                first_period=(
                    None
                    if row["first_period"] is None
                    else date.fromisoformat(str(row["first_period"]))
                ),
                rent_cents=int(row["base_rent_cents"]),
            )
            for row in found
        ]
        total = FirstBillTotal(
            leases=len(rows),
            unbilled=sum(1 for row in rows if row.is_unbilled),
            worst_days=max((row.days for row in rows), default=0),
            unbilled_rent_cents=sum(row.rent_cents for row in rows if row.is_unbilled),
        )
        return sorted(rows, key=lambda row: (-row.days, row.lease_code)), total
