"""Portfolio questions that are about what is still owed and what is given away.

Two reports that read the same tables as the rent roll but answer a different
question: how much deposit the portfolio still holds, and which concessions are
running. They live together because both are about future obligations.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000
DAYS_IN_MONTH = 30


@dataclass(frozen=True)
class DepositLiabilityRow:
    lease_code: str
    tenant: str
    property_code: str
    status: str
    held_cents: Cents
    released_cents: Cents

    @property
    def balance_cents(self) -> Cents:
        return self.held_cents - self.released_cents


@dataclass(frozen=True)
class ConcessionRow:
    lease_code: str
    tenant: str
    property_code: str
    start_date: date
    end_date: date
    percent_bp: int
    reason: str
    rent_cents: Cents = 0

    @property
    def days(self) -> int:
        """Calendar days the concession covers, both ends included."""
        return (self.end_date - self.start_date).days + 1

    @property
    def value_cents(self) -> Cents:
        """What the concession gives away over its window, from the rent it discounts.

        Stated in money rather than in percent because that is what a budget carries: two months at
        fifty percent on a large lease is more than a year at five percent on a small one, and the
        percentage alone cannot say which is which.
        """
        if self.rent_cents <= 0 or self.percent_bp <= 0:
            return 0
        monthly = self.rent_cents * self.percent_bp // BASIS_POINTS
        return monthly * self.days // DAYS_IN_MONTH


class PortfolioReportService(AuditedComponent):
    """Deposit liability and running concessions, read from the same tables."""

    def deposit_liability(self) -> list[DepositLiabilityRow]:
        """What the portfolio still holds of every tenant's deposit.

        A deposit is a liability, not income, so this report exists to answer
        one question at closing: how much of it is still owed back. Deposits
        fully returned are left out.
        """
        rows = self._database.query(
            "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
            "l.status, "
            "COALESCE(sum(CASE WHEN d.kind = 'held' THEN d.amount_cents END), 0) AS held, "
            "COALESCE(sum(CASE WHEN d.kind IN ('deduction', 'refund') "
            "THEN d.amount_cents END), 0) AS released "
            "FROM deposit_movements d JOIN leases l ON l.id = d.lease_id "
            "JOIN parties pt ON pt.id = l.party_id "
            "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
            "GROUP BY l.id, l.code, pt.legal_name, p.code, l.status "
            "HAVING held - released > 0 ORDER BY p.code, l.code"
        )
        return [
            DepositLiabilityRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                status=row["status"],
                held_cents=int(row["held"]),
                released_cents=int(row["released"]),
            )
            for row in rows
        ]

    def concessions(self, *, as_of: date, property_code: str | None = None) -> list[ConcessionRow]:
        """Free rent and other concessions that run on or after ``as_of``.

        Only leases still running are listed: a concession on an ended lease is
        history, and mixing it in would overstate what the portfolio is giving
        away this year.
        """
        rows = self._database.query(
            "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
            "a.start_date, a.end_date, "
            "a.percent_bp, a.reason, l.base_rent_cents FROM rent_abatements a "
            "JOIN tenancies l ON l.id = a.lease_id JOIN parties pt ON pt.id = l.party_id "
            "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
            "WHERE ? BETWEEN l.start_date AND l.through_date AND a.end_date >= ? "
            "AND (? IS NULL OR p.code = ?) "
            "ORDER BY a.start_date, l.code",
            (as_of.isoformat(), as_of.isoformat(), property_code, property_code),
        )
        return [
            ConcessionRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                start_date=date.fromisoformat(row["start_date"]),
                end_date=date.fromisoformat(row["end_date"]),
                percent_bp=int(row["percent_bp"]),
                reason=row["reason"],
                rent_cents=int(row["base_rent_cents"]),
            )
            for row in rows
        ]


@dataclass(frozen=True)
class ConcessionTotal:
    """One party's concessions: how many run, how many days, and what they give away."""

    key: str
    rows: int
    days: int
    given_cents: Cents


def concessions_by(rows: list[ConcessionRow], *, key: str) -> list[ConcessionTotal]:
    """The concessions added up by one column of the row, largest giveaway first."""
    grouped: dict[str, list[ConcessionRow]] = {}
    for row in rows:
        grouped.setdefault(getattr(row, key), []).append(row)
    return sorted(
        (
            ConcessionTotal(
                key=name,
                rows=len(lines),
                days=sum(line.days for line in lines),
                given_cents=sum(line.value_cents for line in lines),
            )
            for name, lines in grouped.items()
        ),
        key=lambda item: (-item.given_cents, item.key),
    )
