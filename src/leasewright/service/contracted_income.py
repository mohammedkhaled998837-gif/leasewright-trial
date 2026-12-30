"""What the leases on the roll are contractually due in each of the coming months.

Billed income is history and collected income is cash; neither says what the portfolio is already
owed for the months ahead. This reads the rent schedule each lease produces and its recurring
charges, and states what every coming month is due before anything is billed, which is the number
a budget is set against and the one a vacancy or a rent step moves.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import month_period
from leasewright.domain.escalations import build_schedule, rent_on
from leasewright.errors import RuleViolation
from leasewright.models.enums import Frequency
from leasewright.money import Cents, apply_ratio
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore, LeaseChargeStore
from leasewright.wiring import AuditedComponent

RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.start_date, l.end_date, "
    "l.base_rent_cents, p.code AS property_code "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)

MONTHS_IN_YEAR = 12
QUARTER_MONTHS = 3


@dataclass(frozen=True)
class ContractedMonth:
    """One coming month: what the running leases are due in rent and in recurring charges."""

    month: str
    leases: int
    rent_cents: Cents
    charges_cents: Cents

    @property
    def total_cents(self) -> Cents:
        return self.rent_cents + self.charges_cents


class ContractedIncomeService(AuditedComponent):
    """Every running lease walked once, month by month, against its own schedule."""

    def months(
        self,
        *,
        as_of: date,
        months: int = 12,
        property_code: str | None = None,
    ) -> list[ContractedMonth]:
        leases = self._database.query(
            RUNNING_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        )
        windows = [month_period(*_year_month(as_of, offset)) for offset in range(1, months + 1)]
        totals = {
            window.start.isoformat(): {"leases": 0, "rent": 0, "charges": 0} for window in windows
        }
        readings = CpiStore(self._database, self._audit).readings()
        for lease in leases:
            schedule = build_schedule(
                lease_code=lease["lease_code"],
                start_date=date.fromisoformat(lease["start_date"]),
                base_rent_cents=int(lease["base_rent_cents"]),
                escalations=EscalationStore(self._database, self._audit).all(
                    int(lease["lease_id"])
                ),
                term_end=None
                if lease["end_date"] is None
                else date.fromisoformat(lease["end_date"]),
                cpi_readings=readings,
            )
            charges = LeaseChargeStore(self._database, self._audit).all(int(lease["lease_id"]))
            for window in windows:
                if not _runs(lease, window.start, window.end):
                    continue
                rent = _rent_on(schedule, window.start, int(lease["base_rent_cents"]))
                if rent == 0:
                    continue
                bucket = totals[window.start.isoformat()]
                bucket["leases"] = int(bucket["leases"]) + 1
                bucket["rent"] = int(bucket["rent"]) + rent
                bucket["charges"] = int(bucket["charges"]) + sum(
                    _monthly_share(
                        charge.amount_cents,
                        charge.frequency,
                        charge.start_date,
                        charge.end_date,
                        window.start,
                    )
                    for charge in charges
                )
        return [
            ContractedMonth(
                month=window.start.isoformat()[:7],
                leases=int(totals[window.start.isoformat()]["leases"]),
                rent_cents=int(totals[window.start.isoformat()]["rent"]),
                charges_cents=int(totals[window.start.isoformat()]["charges"]),
            )
            for window in windows
        ]


def _year_month(day: date, offset: int) -> tuple[int, int]:
    """The year and month ``offset`` whole months after ``day``, without a date library detour."""
    index = day.year * MONTHS_IN_YEAR + (day.month - 1) + offset
    return index // MONTHS_IN_YEAR, index % MONTHS_IN_YEAR + 1


def _runs(lease: object, start: date, end: date) -> bool:
    """Whether the lease is running at any point inside the month."""
    lease_start = date.fromisoformat(lease["start_date"])  # type: ignore[index]
    lease_end = lease["end_date"]  # type: ignore[index]
    if lease_end is not None and date.fromisoformat(lease_end) < start:
        return False
    return lease_start <= end


def _rent_on(schedule: list, day: date, fallback: int) -> Cents:  # type: ignore[type-arg]
    """The rent the schedule states for a day, or the base rent when the day sits outside it."""
    try:
        return rent_on(schedule, day)
    except RuleViolation:
        return fallback


def _monthly_share(
    amount_cents: Cents,
    frequency: Frequency,
    start_date: date,
    end_date: date | None,
    month_start: date,
) -> Cents:
    """A recurring charge spread over one month, with a one-off charge counted in none of them."""
    if start_date > month_start:
        return 0
    if end_date is not None and end_date < month_start:
        return 0
    if frequency is Frequency.MONTHLY:
        return amount_cents
    if frequency is Frequency.QUARTERLY:
        return apply_ratio(amount_cents, 1, QUARTER_MONTHS)
    if frequency is Frequency.ANNUAL:
        return apply_ratio(amount_cents, 1, MONTHS_IN_YEAR)
    return 0


@dataclass(frozen=True)
class ContractedYear:
    """One coming year: the months inside it, the rent and charges they promise together."""

    year: str
    months: int
    leases: int
    rent_cents: Cents
    charges_cents: Cents


def by_year(rows: list[ContractedMonth]) -> list[ContractedYear]:
    """The contracted income added up per calendar year, the nearest year first."""
    grouped: dict[str, list[ContractedMonth]] = {}
    for row in rows:
        grouped.setdefault(row.month[:4], []).append(row)
    return [
        ContractedYear(
            year=year,
            months=len(items),
            leases=max(item.leases for item in items),
            rent_cents=sum(item.rent_cents for item in items),
            charges_cents=sum(item.charges_cents for item in items),
        )
        for year, items in sorted(grouped.items())
    ]
