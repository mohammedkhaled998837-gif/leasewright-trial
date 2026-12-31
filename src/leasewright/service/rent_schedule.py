"""The rent steps of a stored lease, and the rent in force on a day."""

from __future__ import annotations

import sqlite3
from datetime import date

from leasewright.domain.escalations import RentStep, build_schedule, rent_on
from leasewright.errors import RuleViolation
from leasewright.money import Cents
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.wiring import AuditedComponent


class RentScheduleService(AuditedComponent):
    """Reads a lease row together with its escalations and the published CPI changes."""

    def steps(self, lease: sqlite3.Row) -> list[RentStep]:
        """The dated rent of a row with lease_id, lease_code, dates and base_rent_cents."""
        return build_schedule(
            lease_code=str(lease["lease_code"]),
            start_date=date.fromisoformat(lease["start_date"]),
            base_rent_cents=int(lease["base_rent_cents"]),
            escalations=EscalationStore(self._database, self._audit).all(int(lease["lease_id"])),
            term_end=(None if lease["end_date"] is None else date.fromisoformat(lease["end_date"])),
            cpi_readings=CpiStore(self._database, self._audit).readings(),
        )

    def rent_in_force(self, lease: sqlite3.Row, day: date) -> Cents:
        """The rent on ``day``, or the stated base rent outside the lease's own steps."""
        try:
            return rent_on(self.steps(lease), day)
        except RuleViolation:
            return int(lease["base_rent_cents"])
