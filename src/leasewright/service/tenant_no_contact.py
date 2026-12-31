"""Tenants on a running lease with no way to reach them.

A notice, a statement or a demand needs an address to go to. A tenant with neither an email nor a
phone number on file is one the arrears letters silently skip, and the first contact becomes a
visit or a court date.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

NO_CONTACT_SQL = (
    "SELECT pt.code AS party_code, pt.legal_name, l.code AS lease_code, p.code AS property_code, "
    "l.base_rent_cents "
    "FROM tenancies l JOIN parties pt ON pt.id = l.party_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date "
    "AND (pt.email IS NULL OR trim(pt.email) = '') "
    "AND (pt.phone IS NULL OR trim(pt.phone) = '') "
    "ORDER BY p.code, pt.code"
)


@dataclass(frozen=True)
class NoContactRow:
    """One running lease whose tenant carries no email and no phone."""

    party_code: str
    legal_name: str
    lease_code: str
    property_code: str
    rent_cents: Cents


@dataclass(frozen=True)
class NoContactTotal:
    """How many running leases there are, how many have no contact, and the rent at stake."""

    running_leases: int
    unreachable: int
    rent_cents: Cents


class TenantNoContactService(AuditedComponent):
    """One query over the running leases joined to a tenant with no contact details."""

    def rows(self, *, as_of: date) -> tuple[list[NoContactRow], NoContactTotal]:
        found = self._database.query(NO_CONTACT_SQL, (as_of.isoformat(),))
        rows = [
            NoContactRow(
                party_code=str(row["party_code"]),
                legal_name=str(row["legal_name"]),
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                rent_cents=int(row["base_rent_cents"]),
            )
            for row in found
        ]
        running = int(
            self._database.scalar(
                "SELECT count(*) FROM tenancies WHERE ? BETWEEN start_date AND through_date",
                (as_of.isoformat(),),
            )
            or 0
        )
        total = NoContactTotal(
            running_leases=running,
            unreachable=len(rows),
            rent_cents=sum(row.rent_cents for row in rows),
        )
        return rows, total
