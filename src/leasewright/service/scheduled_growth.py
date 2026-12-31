"""The rent the steps already agreed will add over the coming year, which a budget starts from.

The escalation calendar lists the steps and the rent either side of each. Nothing added them up as
growth: what the roll will be earning in twelve months if every agreed step lands. That is the first
line of a budget and it was being added by hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.money import Cents
from leasewright.service.escalation_calendar import EscalationCalendarService
from leasewright.wiring import AuditedComponent

BASIS_POINTS = 10_000
HORIZON_DAYS = 365


@dataclass(frozen=True)
class GrowthRow:
    """One scheduled step and what it adds to a month's rent."""

    lease_code: str
    tenant: str
    property_code: str
    effective_date: date
    rent_before_cents: Cents
    rent_after_cents: Cents

    @property
    def step_cents(self) -> Cents:
        return self.rent_after_cents - self.rent_before_cents


@dataclass(frozen=True)
class GrowthTotal:
    """The roll's monthly rent and what the steps ahead add to it."""

    steps: int
    step_cents: Cents
    rent_cents: Cents

    @property
    def growth_bp(self) -> int:
        if self.rent_cents <= 0:
            return 0
        return self.step_cents * BASIS_POINTS // self.rent_cents


class ScheduledGrowthService(AuditedComponent):
    """The calendar the product already builds, added up as growth."""

    def rows(
        self, *, as_of: date, property_code: str | None = None
    ) -> tuple[list[GrowthRow], GrowthTotal]:
        steps = EscalationCalendarService(self._database, self._audit).rows(
            from_date=as_of,
            to_date=as_of + timedelta(days=HORIZON_DAYS),
            property_code=property_code,
        )
        rows = [
            GrowthRow(
                lease_code=step.lease_code,
                tenant=step.tenant,
                property_code=step.property_code,
                effective_date=step.effective_date,
                rent_before_cents=step.rent_before_cents,
                rent_after_cents=step.rent_after_cents,
            )
            for step in steps
        ]
        found = self._database.query(
            "SELECT COALESCE(sum(l.base_rent_cents), 0) AS rent FROM tenancies l "
            "JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
            "WHERE ? BETWEEN l.start_date AND l.through_date AND (? IS NULL OR p.code = ?)",
            (as_of.isoformat(), property_code, property_code),
        )
        total = GrowthTotal(
            steps=len(rows),
            step_cents=sum(row.step_cents for row in rows),
            rent_cents=int(found[0]["rent"]),
        )
        return sorted(rows, key=lambda row: (row.effective_date, row.lease_code)), total
