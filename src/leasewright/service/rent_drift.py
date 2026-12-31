"""The rent a lease states against the rent its latest bill carries.

The lease carries a base rent and its dated steps, and every bill is worked out from them. A rent
charge added on top bills the rent a second time, and a step entered after the bill went out leaves
that bill short. Either way the tenant is billed something other than what the file says, and the
difference is money every month until somebody notices.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import Period, ProrationBasis
from leasewright.domain.billing import rent_lines
from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.service.rent_schedule import RentScheduleService
from leasewright.wiring import AuditedComponent

RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, p.code AS property_code, "
    "pt.legal_name AS tenant, l.start_date, l.last_day AS end_date, "
    "l.base_rent_cents, l.proration_basis "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date "
    "ORDER BY p.code, l.code"
)

# Manual invoice adjustments carry no charge code. Use their pre-tax amount.
# Leave explicit credits, abatements and adjustments for other supplies out.
BILLED_SQL = (
    ", latest AS (SELECT d.lease_id, max(d.period_start) AS period_start FROM documents d "
    "JOIN base i ON i.id = d.id WHERE d.status NOT IN ('draft', 'void') "
    "AND NOT i.is_percentage AND i.cam_pool_id IS NULL AND d.period_start <= "
    "(SELECT day FROM cutoff) GROUP BY d.lease_id) "
    "SELECT d.lease_id, d.period_start, d.period_end, COALESCE(sum(CASE WHEN c.kind = 'rent' "
    "AND il.source != 'abatement' THEN il.amount_cents ELSE 0 END), 0) "
    "+ coalesce((SELECT sum(a.amount_cents-a.tax_cents) FROM invoice_adjustments a "
    "WHERE a.invoice_id=d.id AND a.source IS NULL AND a.posted_on <= (SELECT day FROM cutoff)),0) "
    "AS billed_cents "
    "FROM latest n JOIN documents d ON d.lease_id = n.lease_id "
    "AND d.period_start = n.period_start AND d.status NOT IN ('draft', 'void') "
    "JOIN base i ON i.id = d.id AND NOT i.is_percentage AND i.cam_pool_id IS NULL "
    "JOIN invoice_lines il ON il.invoice_id = d.id "
    "JOIN charge_codes c ON c.id = il.charge_code_id "
    "GROUP BY d.lease_id"
)


@dataclass(frozen=True)
class RentDriftRow:
    """One running lease: the rent it states and the rent on its latest bill, for that period."""

    lease_code: str
    property_code: str
    tenant: str
    stated_cents: Cents
    billed_cents: Cents

    @property
    def drift_cents(self) -> Cents:
        """What the bill carries beyond the file, negative when it carries less."""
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
    """The stated rent of each running lease beside the rent on its latest bill."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[RentDriftRow], RentDriftTotal]:
        rents = RentScheduleService(self._database, self._audit)
        billed = {
            int(row["lease_id"]): row
            for row in movements(self._database, BILLED_SQL, through=as_of)
        }
        rows: list[RentDriftRow] = []
        for lease in self._database.query(RUNNING_SQL, (as_of.isoformat(),)):
            bill = billed.get(int(lease["lease_id"]))
            stated = rents.rent_in_force(lease, as_of)
            if bill is not None:
                stated = sum(
                    line.amount_cents
                    for line in rent_lines(
                        schedule=rents.steps(lease),
                        period=Period(
                            date.fromisoformat(bill["period_start"]),
                            date.fromisoformat(bill["period_end"]),
                        ),
                        basis=ProrationBasis(lease["proration_basis"]),
                        charge_code_id=0,
                    )
                )
            rows.append(
                RentDriftRow(
                    lease_code=str(lease["lease_code"]),
                    property_code=str(lease["property_code"]),
                    tenant=str(lease["tenant"]),
                    stated_cents=stated,
                    billed_cents=0 if bill is None else int(bill["billed_cents"]),
                )
            )
        if property_code is not None:
            rows = [row for row in rows if row.property_code == property_code]
        total = RentDriftTotal(
            leases=len(rows),
            drifted=sum(1 for row in rows if row.is_drifted),
            over_cents=sum(row.drift_cents for row in rows if row.drift_cents > 0),
            under_cents=sum(-row.drift_cents for row in rows if row.drift_cents < 0),
        )
        return sorted(rows, key=lambda row: (-abs(row.drift_cents), row.lease_code)), total
