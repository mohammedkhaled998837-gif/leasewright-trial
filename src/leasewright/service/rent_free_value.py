"""What the rent-free periods give away, in money and as a share of the rent they sit against.

An abatement report lists the windows that were granted and never says what they cost, and a month
free on the largest unit is not the same concession as one on the smallest. This prices each window
at the lease's own rent and states the total as a share of the rent the roll bills, so a letting
incentive can be argued in money.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000

ABATEMENT_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "a.start_date, a.end_date, a.percent_bp, l.base_rent_cents "
    "FROM rent_abatements a JOIN tenancies l ON l.id = a.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date AND a.start_date <= ? AND "
    "a.end_date >= ? AND (? IS NULL OR p.code = ?) "
    "ORDER BY a.start_date, l.code"
)

RENT_SQL = (
    "SELECT COALESCE(sum(l.base_rent_cents), 0) AS rent FROM tenancies l "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date AND (? IS NULL OR p.code = ?)"
)


def days_between(start: date, end: date) -> int:
    """The days a window covers, both ends counted, never below zero."""
    return max((end - start).days + 1, 0)


@dataclass(frozen=True)
class FreeValueRow:
    """One abatement window priced at the lease's own rent."""

    lease_code: str
    tenant: str
    property_code: str
    start_date: date
    end_date: date
    percent_bp: int
    rent_cents: Cents

    @property
    def days(self) -> int:
        return days_between(self.start_date, self.end_date)

    @property
    def given_cents(self) -> Cents:
        """What the window gives away: the rent for those days at the abated share."""
        daily = self.rent_cents * 12 // 365
        return daily * self.days * self.percent_bp // BASIS_POINTS


@dataclass(frozen=True)
class FreeValueTotal:
    """The concessions in force on a day and the rent they sit against."""

    windows: int
    given_cents: Cents
    rent_cents: Cents

    @property
    def share_bp(self) -> int:
        if self.rent_cents <= 0:
            return 0
        return self.given_cents * BASIS_POINTS // self.rent_cents


class RentFreeValueService(AuditedComponent):
    """One query over the abatements in force on a day, priced at the lease rent."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[FreeValueRow], FreeValueTotal]:
        day = as_of.isoformat()
        found = self._database.query(ABATEMENT_SQL, (day, day, day, property_code, property_code))
        rows = [
            FreeValueRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                start_date=date.fromisoformat(str(row["start_date"])),
                end_date=date.fromisoformat(str(row["end_date"])),
                percent_bp=int(row["percent_bp"]),
                rent_cents=int(row["base_rent_cents"]),
            )
            for row in found
        ]
        rent = self._database.query(RENT_SQL, (day, property_code, property_code))
        total = FreeValueTotal(
            windows=len(rows),
            given_cents=sum(row.given_cents for row in rows),
            rent_cents=int(rent[0]["rent"]),
        )
        return sorted(rows, key=lambda row: (-row.given_cents, row.lease_code)), total
