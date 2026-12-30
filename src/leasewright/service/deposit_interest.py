"""What the deposits the portfolio holds have earned, if the lease or the law says they earn.

A deposit is the tenant's money, and in most jurisdictions it either earns interest or the landlord
may keep the interest for holding it. Either way the number matters twice: at return, and when a
portfolio is sold with its deposits attached. This states, per lease, what is held, since when, and
what a rate would have earned on it, so the answer is read rather than worked out per lease.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.domain.deposits import HELD
from leasewright.errors import UnusableInput
from leasewright.money import Cents, apply_ratio
from leasewright.store.deposits import DepositStore
from leasewright.wiring import AuditedComponent

MONTHS_IN_YEAR = 12
AGE_BUCKETS = ((6, "0-6"), (12, "7-12"), (24, "13-24"), (None, "25+"))
BASIS_POINTS = 10_000
RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, pt.legal_name AS tenant, "
    "p.code AS property_code "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class DepositInterestRow:
    """One lease's deposit: what is held, how long, and what a rate earns on it."""

    lease_code: str
    tenant: str
    property_code: str
    held_cents: Cents
    held_from: date
    months_held: int
    rate_bp: int
    interest_cents: Cents

    @property
    def is_past_a_year(self) -> bool:
        """A deposit held past a year is the one a tenant asks about when they leave."""
        return self.months_held >= MONTHS_IN_YEAR


MONTHS_IN_YEAR = 12


class DepositInterestService(AuditedComponent):
    """The running leases, with the deposit ledger read against the rate asked for."""

    def rows(
        self, *, as_of: date, rate_bp: int, property_code: str | None = None
    ) -> list[DepositInterestRow]:
        if rate_bp < 0:
            raise UnusableInput("a deposit rate cannot be negative", field="rate_bp")
        deposits = DepositStore(self._database, self._audit)
        found: list[DepositInterestRow] = []
        for lease in self._database.query(
            RUNNING_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        ):
            ledger = deposits.ledger(int(lease["lease_id"]))
            held = [item for item in ledger.movements if item.kind == HELD]
            if not held:
                continue
            balance = ledger.balance_cents
            if balance <= 0:
                continue
            held_from = held[0].occurred_on
            months = months_between(held_from, as_of)
            found.append(
                DepositInterestRow(
                    lease_code=lease["lease_code"],
                    tenant=lease["tenant"],
                    property_code=lease["property_code"],
                    held_cents=balance,
                    held_from=held_from,
                    months_held=months,
                    rate_bp=rate_bp,
                    interest_cents=interest_on(balance, rate_bp=rate_bp, months=months),
                )
            )
        return sorted(found, key=lambda row: (-row.interest_cents, row.lease_code))

    def totals(self, rows: list[DepositInterestRow]) -> tuple[Cents, Cents, int]:
        """What is held, what it earned, and how many leases have held theirs past a year."""
        return (
            sum(row.held_cents for row in rows),
            sum(row.interest_cents for row in rows),
            sum(1 for row in rows if row.is_past_a_year),
        )


def months_between(start: date, end: date) -> int:
    """Whole months from ``start`` to ``end``, never negative.

    Whole months rather than days: an interest term is written per month, and paying a part month
    would invent a number the agreement does not carry.
    """
    months = (end.year - start.year) * MONTHS_IN_YEAR + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    return max(months, 0)


def interest_on(held_cents: Cents, *, rate_bp: int, months: int) -> Cents:
    """Simple interest on a held balance, at a monthly-compounded-free rate.

    Simple rather than compounded: a deposit agreement that compounds would say so, and compounding
    silently would overstate what the landlord owes on the oldest deposits.
    """
    if held_cents <= 0 or rate_bp <= 0 or months <= 0:
        return 0
    yearly = apply_ratio(held_cents, rate_bp, BASIS_POINTS)
    return yearly * months // MONTHS_IN_YEAR


def age_bucket(months_held: int) -> str:
    """Which hold-length band a deposit sits in, longest band last."""
    for limit, label in AGE_BUCKETS:
        if limit is None or months_held <= limit:
            return label
    return "25+"


@dataclass(frozen=True)
class DepositAge:
    """One band of hold lengths: how many deposits sit in it and what they hold between them."""

    bucket: str
    leases: int
    held_cents: Cents


def by_age(rows: list[DepositInterestRow]) -> list[DepositAge]:
    """The deposits banded by how long they have been held, longest band last.

    A deposit held for years is the one a return or a sale has to settle first, so the profile is
    read as bands rather than lease by lease.
    """
    order = {label: position for position, (_, label) in enumerate(AGE_BUCKETS)}
    grouped: dict[str, list[DepositInterestRow]] = {}
    for row in rows:
        grouped.setdefault(age_bucket(row.months_held), []).append(row)
    found = [
        DepositAge(
            bucket=bucket,
            leases=len(lines),
            held_cents=sum(line.held_cents for line in lines),
        )
        for bucket, lines in grouped.items()
    ]
    return sorted(found, key=lambda item: order.get(item.bucket, len(order)))


@dataclass(frozen=True)
class PropertyInterest:
    """One property's deposits: what is held, and what the rate earns on the whole of it."""

    property_code: str
    leases: int
    held_cents: Cents
    interest_cents: Cents
    longest_months_held: int


def by_property(rows: list[DepositInterestRow]) -> list[PropertyInterest]:
    """The interest per property, the largest holding first, which is where the liability sits."""
    grouped: dict[str, list[DepositInterestRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyInterest(
                property_code=property_code,
                leases=len(lines),
                held_cents=sum(line.held_cents for line in lines),
                interest_cents=sum(line.interest_cents for line in lines),
                longest_months_held=max(line.months_held for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (-item.held_cents, item.property_code),
    )


@dataclass(frozen=True)
class TenantInterest:
    """One tenant's deposits: what is held and what the rate earns on the whole of it."""

    tenant: str
    leases: int
    held_cents: Cents
    interest_cents: Cents


def by_tenant(rows: list[DepositInterestRow]) -> list[TenantInterest]:
    """The interest per tenant, largest holding first, so a return is prepared per tenant."""
    grouped: dict[str, list[DepositInterestRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantInterest(
                tenant=tenant,
                leases=len(lines),
                held_cents=sum(line.held_cents for line in lines),
                interest_cents=sum(line.interest_cents for line in lines),
            )
            for tenant, lines in grouped.items()
        ),
        key=lambda item: (-item.held_cents, item.tenant),
    )


@dataclass(frozen=True)
class PeriodInterest:
    """One period of deposits taken in: what is held from it and what it has earned."""

    period: str
    leases: int
    held_cents: Cents
    interest_cents: Cents


def _period_of(day: date, months_per_period: int) -> str:
    if months_per_period == 1:
        return day.strftime("%Y-%m")
    if months_per_period == MONTHS_IN_YEAR:
        return str(day.year)
    quarter = (day.month - 1) // months_per_period + 1
    return f"{day.year}-Q{quarter}"


def by_period(rows: list[DepositInterestRow], *, months_per_period: int) -> list[PeriodInterest]:
    """The deposits banded by the period they were taken in, earliest first.

    A return run settles deposits cohort by cohort, so the period a deposit was taken in is the
    group settled together.
    """
    grouped: dict[str, list[DepositInterestRow]] = {}
    for row in rows:
        grouped.setdefault(_period_of(row.held_from, months_per_period), []).append(row)
    return sorted(
        (
            PeriodInterest(
                period=period,
                leases=len(lines),
                held_cents=sum(line.held_cents for line in lines),
                interest_cents=sum(line.interest_cents for line in lines),
            )
            for period, lines in grouped.items()
        ),
        key=lambda item: item.period,
    )


@dataclass(frozen=True)
class InterestBand:
    """One band of how long a deposit has been held: how many leases and what it earns."""

    band: str
    leases: int
    interest_cents: Cents


BANDS = ((12, "inside a year"), (24, "one to two years"), (60, "two to five years"))


def band_for(months_held: int) -> str:
    """Which band a deposit's holding period falls in, the shortest first."""
    for limit, label in BANDS:
        if months_held <= limit:
            return label
    return "over five years"


def by_band(rows: list[DepositInterestRow]) -> list[InterestBand]:
    """The deposits banded by how long they have been held, the shortest first."""
    grouped: dict[str, list[DepositInterestRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.months_held), []).append(row)
    order = [label for _, label in BANDS] + ["over five years"]
    return [
        InterestBand(
            band=band,
            leases=len(grouped[band]),
            interest_cents=sum(item.interest_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]
