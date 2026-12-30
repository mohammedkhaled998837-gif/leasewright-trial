"""What the roll loses if a notice deadline passes: the rent still promised by the leases.

A due-option list says how many decisions are open. It does not say what is at stake: an option on a
small unit and one on the largest unit read the same on that list. This prices each decision by the
rent the lease still promises, so the office knows which deadlines cost money and which cost a form.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.money import Cents
from leasewright.service.renewal_pipeline import RenewalPipelineService
from leasewright.wiring import AuditedComponent

REMAINING_SQL = (
    "SELECT l.code AS lease_code, l.base_rent_cents, l.end_date FROM leases l WHERE l.id = ?"
)

HORIZONS = ((30, "inside a month"), (60, "inside two months"), (90, "inside a quarter"))


@dataclass(frozen=True)
class ExposureRow:
    """One decision and the rent its lease still promises, which is what missing it costs."""

    lease_code: str
    tenant: str
    property_code: str
    kind: str
    decide_by: date
    days_left: int
    rent_cents: Cents
    months_left: int

    @property
    def at_stake_cents(self) -> Cents:
        """The rent still to come under the lease, which is what a missed notice gives up."""
        return self.rent_cents * self.months_left


@dataclass(frozen=True)
class ExposureTotal:
    """One horizon of deadlines: how many decisions fall in it and what rent they carry."""

    horizon: str
    decisions: int
    at_stake_cents: Cents


def horizon_for(days_left: int) -> str:
    """Which horizon a deadline falls in, the soonest first."""
    for limit, label in HORIZONS:
        if days_left <= limit:
            return label
    return "later than a quarter"


class NoticeExposureService(AuditedComponent):
    """The due options priced by the rent behind them, one query each."""

    def rows(self, *, as_of: date, within_days: int = 90) -> list[ExposureRow]:
        due = RenewalPipelineService(self._database, self._audit).due(
            as_of=as_of, within_days=within_days
        )
        priced: list[ExposureRow] = []
        for option in due:
            found = self._database.query(REMAINING_SQL, (option.lease_id,))
            if not found:
                continue
            lease = found[0]
            rent = int(lease["base_rent_cents"])
            ends_on = lease["end_date"]
            months_left = 1
            if ends_on is not None:
                months_left = max(1, _months_between(as_of, date.fromisoformat(str(ends_on))))
            priced.append(
                ExposureRow(
                    lease_code=option.lease_code,
                    tenant=option.tenant,
                    property_code=option.property_code,
                    kind=option.kind,
                    decide_by=option.decide_by,
                    days_left=option.days_left,
                    rent_cents=rent,
                    months_left=months_left,
                )
            )
        return sorted(priced, key=lambda row: (row.days_left, row.lease_code))

    def totals(self, rows: list[ExposureRow]) -> list[ExposureTotal]:
        """The deadlines added up per horizon, the soonest first."""
        grouped: dict[str, list[ExposureRow]] = {}
        for row in rows:
            grouped.setdefault(horizon_for(row.days_left), []).append(row)
        order = [label for _, label in HORIZONS] + ["later than a quarter"]
        return [
            ExposureTotal(
                horizon=horizon,
                decisions=len(grouped[horizon]),
                at_stake_cents=sum(item.at_stake_cents for item in grouped[horizon]),
            )
            for horizon in order
            if horizon in grouped
        ]


def _months_between(start: date, end: date) -> int:
    """Whole months from one day to another, never below zero."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    return max(0, months)
