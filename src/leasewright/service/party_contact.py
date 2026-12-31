"""Running leases whose tenant has no way to receive a statement.

A statement, a demand letter and a renewal notice all leave by email or post. A tenant record with
neither is a letter that never arrives, and the office finds out when the arrears call comes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

CONTACT_SQL = (
    "SELECT pt.code AS party_code, pt.legal_name AS tenant, pt.email, pt.billing_street, "
    "count(l.id) AS leases "
    "FROM parties pt JOIN tenancies l ON l.party_id = pt.id "
    "WHERE ? BETWEEN l.start_date AND l.through_date "
    "GROUP BY pt.id ORDER BY pt.legal_name"
)


@dataclass(frozen=True)
class ContactRow:
    """One tenant on a running lease and the ways a letter could reach them."""

    party_code: str
    tenant: str
    email: str
    billing_street: str
    leases: int

    @property
    def has_email(self) -> bool:
        return bool(self.email.strip())

    @property
    def has_post(self) -> bool:
        return bool(self.billing_street.strip())

    @property
    def is_unreachable(self) -> bool:
        """Neither an address nor an email: nothing the office sends can arrive."""
        return not self.has_email and not self.has_post


@dataclass(frozen=True)
class ContactTotal:
    """How many tenants run leases, how many have no email and how many have no way at all."""

    tenants: int
    without_email: int
    unreachable: int


class PartyContactService(AuditedComponent):
    """One query over the tenants and the contact fields a letter needs."""

    def rows(self, *, as_of: date) -> tuple[list[ContactRow], ContactTotal]:
        found = self._database.query(CONTACT_SQL, (as_of.isoformat(),))
        rows = [
            ContactRow(
                party_code=str(row["party_code"]),
                tenant=str(row["tenant"]),
                email=str(row["email"] or ""),
                billing_street=str(row["billing_street"] or ""),
                leases=int(row["leases"]),
            )
            for row in found
        ]
        total = ContactTotal(
            tenants=len(rows),
            without_email=sum(1 for row in rows if not row.has_email),
            unreachable=sum(1 for row in rows if row.is_unreachable),
        )
        return sorted(rows, key=lambda row: (not row.is_unreachable, row.tenant)), total
