"""The rent still contracted under the leases on the roll: the backlog a valuation is built on.

The roll states one month's rent and the expiry ladder states how much of it stops each year. What
a buyer or a lender prices is the sum of both: the rent the leases still promise between today and
the day each one ends. Open ended leases promise nothing beyond their notice, so they are counted
apart rather than guessed at.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.calendar_math import months_between
from leasewright.domain.escalations import build_schedule, rent_on
from leasewright.errors import RuleViolation
from leasewright.money import Cents
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.wiring import AuditedComponent

RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.start_date, l.end_date, l.base_rent_cents, "
    "p.code AS property_code "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class LeaseBacklogRow:
    """One lease and the rent it still promises, with the months it has left to promise it."""

    lease_code: str
    property_code: str
    ends_on: date | None
    months_left: int
    rent_cents: Cents
    backlog_cents: Cents


@dataclass(frozen=True)
class BacklogTotal:
    property_code: str
    leases: int
    months_left: int
    monthly_rent_cents: Cents
    backlog_cents: Cents
    open_ended: int


class LeaseBacklogService(AuditedComponent):
    """Every running lease priced from its own schedule, then added up per property."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[LeaseBacklogRow]:
        leases = self._database.query(
            RUNNING_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        )
        readings = CpiStore(self._database, self._audit).readings()
        found: list[LeaseBacklogRow] = []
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
            try:
                rent = rent_on(schedule, as_of)
            except RuleViolation:
                rent = int(lease["base_rent_cents"])
            ends_on = None if lease["end_date"] is None else date.fromisoformat(lease["end_date"])
            months = 0 if ends_on is None else max(months_between(as_of, ends_on), 0)
            found.append(
                LeaseBacklogRow(
                    lease_code=lease["lease_code"],
                    property_code=lease["property_code"],
                    ends_on=ends_on,
                    months_left=months,
                    rent_cents=rent,
                    backlog_cents=rent * months,
                )
            )
        return found

    def totals(self, rows: list[LeaseBacklogRow]) -> list[BacklogTotal]:
        """The backlog per property, with the open ended leases counted rather than priced."""
        by_property: dict[str, list[LeaseBacklogRow]] = {}
        for row in rows:
            by_property.setdefault(row.property_code, []).append(row)
        return [
            BacklogTotal(
                property_code=property_code,
                leases=len(items),
                months_left=sum(item.months_left for item in items),
                monthly_rent_cents=sum(item.rent_cents for item in items),
                backlog_cents=sum(item.backlog_cents for item in items),
                open_ended=sum(1 for item in items if item.ends_on is None),
            )
            for property_code, items in sorted(by_property.items())
        ]


@dataclass(frozen=True)
class BacklogHorizon:
    """One horizon of months left: how many leases end in it and what rent they still promise."""

    horizon: str
    leases: int
    monthly_rent_cents: Cents
    backlog_cents: Cents


HORIZONS = ((12, "inside a year"), (24, "inside two years"), (60, "inside five years"))


def horizon_for(months_left: int) -> str:
    """Which horizon a lease's remaining months fall in, the soonest first."""
    for limit, label in HORIZONS:
        if months_left <= limit:
            return label
    return "over five years"


def by_horizon(rows: list[LeaseBacklogRow]) -> list[BacklogHorizon]:
    """The contracted rent split by how soon it runs out, the soonest first."""
    grouped: dict[str, list[LeaseBacklogRow]] = {}
    for row in rows:
        grouped.setdefault(horizon_for(row.months_left), []).append(row)
    order = [label for _, label in HORIZONS] + ["over five years"]
    return [
        BacklogHorizon(
            horizon=horizon,
            leases=len(grouped[horizon]),
            monthly_rent_cents=sum(item.rent_cents for item in grouped[horizon]),
            backlog_cents=sum(item.backlog_cents for item in grouped[horizon]),
        )
        for horizon in order
        if horizon in grouped
    ]
