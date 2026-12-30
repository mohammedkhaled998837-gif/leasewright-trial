"""Which running leases carry no insurance charge, which is cover the office is paying for.

An insurance expiry report watches the policies that are in force. It cannot see a lease that never
had one, and that is the exposure: rent running with nothing insuring the unit behind it. This lists
the running leases with no insurance charge in force on a given day, and the rent they carry.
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

INSURED_SQL = (
    "SELECT DISTINCT lc.lease_id FROM lease_charges lc "
    "JOIN charge_codes c ON c.id = lc.charge_code_id "
    "WHERE c.kind = 'insurance' AND lc.start_date <= ? "
    "AND (lc.end_date IS NULL OR lc.end_date >= ?)"
)


@dataclass(frozen=True)
class GapRow:
    """One running lease with no insurance charge in force and the rent it carries."""

    lease_code: str
    tenant: str
    property_code: str
    unit_code: str
    rent_cents: Cents


@dataclass(frozen=True)
class GapTotal:
    """The roll and how much of its rent runs without an insurance charge."""

    leases: int
    uncovered_leases: int
    rent_cents: Cents
    uncovered_rent_cents: Cents

    @property
    def uncovered_bp(self) -> int:
        if self.rent_cents <= 0:
            return 0
        return self.uncovered_rent_cents * 10_000 // self.rent_cents


class InsuranceGapService(AuditedComponent):
    """Two queries: the running roll and the leases with insurance in force."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[GapRow], GapTotal]:
        day = as_of.isoformat()
        running = self._database.query(RUNNING_SQL, (day, day, property_code, property_code))
        insured = {int(row["lease_id"]) for row in self._database.query(INSURED_SQL, (day, day))}
        gaps = [
            GapRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                unit_code=row["unit_code"],
                rent_cents=int(row["base_rent_cents"]),
            )
            for row in running
            if int(row["lease_id"]) not in insured
        ]
        total = GapTotal(
            leases=len(running),
            uncovered_leases=len(gaps),
            rent_cents=sum(int(row["base_rent_cents"]) for row in running),
            uncovered_rent_cents=sum(item.rent_cents for item in gaps),
        )
        return sorted(gaps, key=lambda item: (-item.rent_cents, item.lease_code)), total
