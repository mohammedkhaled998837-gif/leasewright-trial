"""Running leases with no rent step on them at all.

A lease with a term of a year or more is expected to carry a step: the market moves and the rent
should follow. A lease with none bills the same figure for its whole term, and nobody sees it
because a missing step is an absence, not a number.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

MISSING_SQL = (
    "SELECT l.code AS lease_code, p.code AS property_code, l.start_date, l.end_date, "
    "l.base_rent_cents, "
    "(SELECT count(*) FROM lease_escalations e WHERE e.lease_id = l.id) AS steps "
    "FROM leases l JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "ORDER BY p.code, l.code"
)

MINIMUM_TERM_DAYS = 365


@dataclass(frozen=True)
class MissingStepRow:
    """One running lease, its term and the steps it carries."""

    lease_code: str
    property_code: str
    start_date: date
    end_date: date | None
    rent_cents: Cents
    steps: int

    def term_days(self, as_of: date) -> int:
        """The days of term that have run by the day asked about."""
        end = as_of if self.end_date is None else min(self.end_date, as_of)
        return max((end - self.start_date).days + 1, 0)

    def is_missing(self, as_of: date) -> bool:
        """A lease long enough to expect a step, carrying none."""
        return self.steps == 0 and self.term_days(as_of) >= MINIMUM_TERM_DAYS


@dataclass(frozen=True)
class MissingStepTotal:
    """How many leases were looked at, how many carry no step, and what they bill a month."""

    leases: int
    missing: int
    rent_cents: Cents


class MissingStepService(AuditedComponent):
    """One query over the running leases and the steps they carry."""

    def rows(self, *, as_of: date) -> tuple[list[MissingStepRow], MissingStepTotal]:
        found = self._database.query(MISSING_SQL, (as_of.isoformat(),))
        rows = [
            MissingStepRow(
                lease_code=str(row["lease_code"]),
                property_code=str(row["property_code"]),
                start_date=date.fromisoformat(str(row["start_date"])),
                end_date=(
                    None if row["end_date"] is None else date.fromisoformat(str(row["end_date"]))
                ),
                rent_cents=int(row["base_rent_cents"]),
                steps=int(row["steps"]),
            )
            for row in found
        ]
        total = MissingStepTotal(
            leases=len(rows),
            missing=sum(1 for row in rows if row.is_missing(as_of)),
            rent_cents=sum(row.rent_cents for row in rows if row.is_missing(as_of)),
        )
        return sorted(rows, key=lambda row: (not row.is_missing(as_of), row.lease_code)), total
