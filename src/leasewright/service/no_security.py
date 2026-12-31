"""Running leases with no deposit on the file and nothing held.

Security is the only money the office can keep when a tenant walks out owing. A running lease with
no deposit term and no hold has none, and the arrears it leaves are chased, not covered.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

SECURITY_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, pt.legal_name AS tenant, "
    "l.start_date, l.deposit_cents, "
    "COALESCE((SELECT sum(dm.amount_cents) FROM deposit_movements dm "
    "WHERE dm.lease_id = l.id AND dm.occurred_on <= ? AND dm.kind = 'held'), 0) "
    "- COALESCE((SELECT sum(dm.amount_cents) FROM deposit_movements dm "
    "WHERE dm.lease_id = l.id AND dm.occurred_on <= ? AND dm.kind IN "
    "('deduction', 'refund')), 0) AS held_cents "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class NoSecurityRow:
    """One running lease with no deposit term and no money held."""

    lease_code: str
    property_code: str
    tenant: str
    start_date: date
    stated_cents: Cents
    held_cents: Cents

    @property
    def has_security(self) -> bool:
        return self.stated_cents > 0 or self.held_cents > 0


@dataclass(frozen=True)
class NoSecurityTotal:
    """How many running leases there are and how many carry no security at all."""

    leases: int
    unsecured: int


class NoSecurityService(AuditedComponent):
    """One query over the running leases and the deposit they promise or hold."""

    def rows(self, *, as_of: date) -> tuple[list[NoSecurityRow], NoSecurityTotal]:
        found = self._database.query(SECURITY_SQL, (as_of.isoformat(),) * 3)
        rows = [
            NoSecurityRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                tenant=str(row["tenant"]),
                start_date=date.fromisoformat(str(row["start_date"])),
                stated_cents=int(row["deposit_cents"]),
                held_cents=int(row["held_cents"]),
            )
            for row in found
        ]
        total = NoSecurityTotal(
            leases=len(rows),
            unsecured=sum(1 for row in rows if not row.has_security),
        )
        return sorted(rows, key=lambda row: (row.has_security, row.lease_code)), total
