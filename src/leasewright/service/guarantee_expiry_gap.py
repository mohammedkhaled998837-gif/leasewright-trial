"""The day a guarantee runs out against the day the lease it covers runs out.

A guarantee that expires before the tenancy does stops covering the arrears of the last months,
which are usually the ones that matter. The two dates sit on different records, so nobody sees the
shortfall until somebody tries to call on the guarantee.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

EXPIRY_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, pt.legal_name AS party, "
    "g.expires_on, l.end_date "
    "FROM lease_guarantors g JOIN leases l ON l.id = g.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = g.party_id "
    "WHERE g.expires_on IS NOT NULL AND l.end_date IS NOT NULL "
    "AND (l.status='draft' OR l.id IN (SELECT id FROM tenancies "
    "WHERE ? BETWEEN start_date AND through_date)) "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class GuaranteeExpiryRow:
    """One guarantee with an expiry and the term it is supposed to cover."""

    lease_code: str
    property_code: str
    party: str
    expires_on: date
    lease_end: date

    @property
    def days_short(self) -> int:
        """How many days of the term the guarantee does not cover."""
        return max((self.lease_end - self.expires_on).days, 0)

    @property
    def is_short(self) -> bool:
        return self.days_short > 0


@dataclass(frozen=True)
class GuaranteeExpiryTotal:
    """How many guarantees carry an expiry, and how many stop before the term does."""

    guarantees: int
    short: int
    days_short: int


class GuaranteeExpiryGapService(AuditedComponent):
    """One query over the guarantees that expire and the terms they sit on."""

    def rows(self, *, as_of: date) -> tuple[list[GuaranteeExpiryRow], GuaranteeExpiryTotal]:
        found = self._database.query(EXPIRY_SQL, (as_of.isoformat(),))
        rows = [
            GuaranteeExpiryRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                party=str(row["party"]),
                expires_on=date.fromisoformat(str(row["expires_on"])),
                lease_end=date.fromisoformat(str(row["end_date"])),
            )
            for row in found
        ]
        total = GuaranteeExpiryTotal(
            guarantees=len(rows),
            short=sum(1 for row in rows if row.is_short),
            days_short=sum(row.days_short for row in rows),
        )
        return sorted(rows, key=lambda row: (-row.days_short, row.lease_code)), total
