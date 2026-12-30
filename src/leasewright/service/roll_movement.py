"""What changed on the roll between two dates: the tenancies that began, ended or stepped up.

A rent roll read on two dates shows a difference, not a reason. The reason is one of three
things: a tenancy began, a tenancy ended, or a lease stepped its rent up. This walks the three
in one window and prices each, so a fall in income can be traced to the line that caused it
instead of being explained from memory.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from leasewright.domain.escalations import RentStep, build_schedule, rent_on
from leasewright.errors import RuleViolation, UnusableInput
from leasewright.money import Cents
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.wiring import AuditedComponent

STARTED = "started"
ENDED = "ended"
STEPPED = "stepped up"

STARTED_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, p.code AS property_code, "
    "u.code AS unit_code, pt.legal_name AS tenant, l.start_date AS on_date, "
    "l.base_rent_cents AS rent_cents "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.start_date >= ? AND l.start_date <= ? AND (? IS NULL OR p.code = ?) "
    "ORDER BY l.start_date, l.code"
)

ENDED_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, p.code AS property_code, "
    "u.code AS unit_code, pt.legal_name AS tenant, "
    "COALESCE(l.terminated_on, l.end_date) AS on_date, l.base_rent_cents AS rent_cents "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE COALESCE(l.terminated_on, l.end_date) >= ? "
    "AND COALESCE(l.terminated_on, l.end_date) <= ? AND (? IS NULL OR p.code = ?) "
    "ORDER BY on_date, l.code"
)

STEPPED_SQL = (
    "SELECT e.effective_date AS on_date, l.id AS lease_id, l.code AS lease_code, "
    "p.code AS property_code, u.code AS unit_code, pt.legal_name AS tenant "
    "FROM lease_escalations e JOIN leases l ON l.id = e.lease_id "
    "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE e.effective_date >= ? AND e.effective_date <= ? AND (? IS NULL OR p.code = ?) "
    "ORDER BY e.effective_date, l.code"
)


@dataclass(frozen=True)
class RollMovementRow:
    """One reason the roll moved: a tenancy in, a tenancy out, or a rent step."""

    on_date: date
    kind: str
    property_code: str
    unit_code: str
    lease_code: str
    tenant: str
    rent_before_cents: Cents
    rent_after_cents: Cents

    @property
    def delta_cents(self) -> Cents:
        return self.rent_after_cents - self.rent_before_cents


@dataclass(frozen=True)
class RollMovementTotal:
    property_code: str
    started: int
    ended: int
    stepped: int
    delta_cents: Cents


class RollMovementService(AuditedComponent):
    """The three events the roll is made of, read in one window."""

    def movements(
        self,
        *,
        from_date: date,
        to_date: date,
        property_code: str | None = None,
    ) -> list[RollMovementRow]:
        if to_date < from_date:
            raise UnusableInput("the window ends before it starts", field="to_date")
        window = (from_date.isoformat(), to_date.isoformat(), property_code, property_code)
        found: list[RollMovementRow] = []
        for row in self._database.query(STARTED_SQL, window):
            found.append(
                RollMovementRow(
                    on_date=date.fromisoformat(row["on_date"]),
                    kind=STARTED,
                    property_code=row["property_code"],
                    unit_code=row["unit_code"],
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    rent_before_cents=0,
                    rent_after_cents=int(row["rent_cents"]),
                )
            )
        for row in self._database.query(ENDED_SQL, window):
            found.append(
                RollMovementRow(
                    on_date=date.fromisoformat(row["on_date"]),
                    kind=ENDED,
                    property_code=row["property_code"],
                    unit_code=row["unit_code"],
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    rent_before_cents=int(row["rent_cents"]),
                    rent_after_cents=0,
                )
            )
        found.extend(self._steps(window))
        return sorted(found, key=lambda item: (item.on_date, item.property_code, item.unit_code))

    def _steps(self, window: tuple[str, str, str | None, str | None]) -> list[RollMovementRow]:
        """A rent step moves the roll by the difference it makes, not by the new rent."""
        rows = self._database.query(STEPPED_SQL, window)
        if not rows:
            return []
        readings = CpiStore(self._database, self._audit).readings()
        by_lease: dict[int, list[Any]] = {}
        for row in rows:
            by_lease.setdefault(int(row["lease_id"]), []).append(row)
        found: list[RollMovementRow] = []
        for lease_id, events in by_lease.items():
            lease = self._database.query_one(
                "SELECT code, start_date, end_date, base_rent_cents FROM leases WHERE id = ?",
                (lease_id,),
            )
            if lease is None:
                continue
            schedule = build_schedule(
                lease_code=lease["code"],
                start_date=date.fromisoformat(lease["start_date"]),
                base_rent_cents=int(lease["base_rent_cents"]),
                escalations=EscalationStore(self._database, self._audit).all(lease_id),
                term_end=None
                if lease["end_date"] is None
                else date.fromisoformat(lease["end_date"]),
                cpi_readings=readings,
            )
            for event in events:
                effective = date.fromisoformat(event["on_date"])
                found.append(
                    RollMovementRow(
                        on_date=effective,
                        kind=STEPPED,
                        property_code=str(event["property_code"]),
                        unit_code=str(event["unit_code"]),
                        lease_code=str(event["lease_code"]),
                        tenant=str(event["tenant"]),
                        rent_before_cents=_rent(schedule, effective - timedelta(days=1)),
                        rent_after_cents=_rent(schedule, effective),
                    )
                )
        return found

    def totals(self, rows: list[RollMovementRow]) -> list[RollMovementTotal]:
        """Per property: how many tenancies began, ended or stepped, and what the roll moved by."""
        by_property: dict[str, list[RollMovementRow]] = {}
        for row in rows:
            by_property.setdefault(row.property_code, []).append(row)
        totals: list[RollMovementTotal] = []
        for property_code, items in sorted(by_property.items()):
            totals.append(
                RollMovementTotal(
                    property_code=property_code,
                    started=sum(1 for item in items if item.kind == STARTED),
                    ended=sum(1 for item in items if item.kind == ENDED),
                    stepped=sum(1 for item in items if item.kind == STEPPED),
                    delta_cents=sum(item.delta_cents for item in items),
                )
            )
        return totals


def _rent(schedule: Sequence[RentStep], day: date) -> Cents:
    """The rent in force on a day, or nothing when the lease did not run that day."""
    try:
        return rent_on(schedule, day)
    except RuleViolation:
        return 0


@dataclass(frozen=True)
class MonthMovement:
    """One month the roll moved in: what came in, what went out and how far the rent moved."""

    period: str
    started: int
    ended: int
    stepped: int
    delta_cents: Cents


def by_month(rows: list[RollMovementRow]) -> list[MonthMovement]:
    """The movement added up per month, the oldest month first."""
    grouped: dict[str, list[RollMovementRow]] = {}
    for row in rows:
        grouped.setdefault(row.on_date.strftime("%Y-%m"), []).append(row)
    return [
        MonthMovement(
            period=period,
            started=sum(1 for item in items if item.kind == "started"),
            ended=sum(1 for item in items if item.kind == "ended"),
            stepped=sum(1 for item in items if item.kind == "stepped"),
            delta_cents=sum(item.delta_cents for item in items),
        )
        for period, items in sorted(grouped.items())
    ]
