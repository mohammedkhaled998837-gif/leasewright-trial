"""How long a tenancy actually lasts, which is what a letting budget is built on.

A turnover rate says how many tenancies ended; it does not say whether they ran three years or three
months. Two properties can turn over the same number of units a year with very different tenancy
lengths, and only the length says what a re-letting costs in fees and empty days. This measures the
months each ended tenancy ran and adds them up per property.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.wiring import AuditedComponent

ENDED_SQL = (
    "SELECT l.code AS lease_code, l.start_date, l.end_date, l.terminated_on, "
    "p.code AS property_code "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "WHERE l.status IN ('expired', 'terminated') AND l.start_date <= ? "
    "AND (COALESCE(l.terminated_on, l.end_date) IS NULL "
    "     OR COALESCE(l.terminated_on, l.end_date) <= ?) "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)


@dataclass(frozen=True)
class TenancyRow:
    """One ended tenancy and how many whole months it ran."""

    lease_code: str
    property_code: str
    started_on: date
    ended_on: date
    months: int


@dataclass(frozen=True)
class LengthByProperty:
    """One property's ended tenancies: how many and how long they ran on average."""

    property_code: str
    tenancies: int
    months: int
    shortest_months: int
    longest_months: int

    @property
    def average_months(self) -> float:
        if self.tenancies <= 0:
            return 0.0
        return round(self.months / self.tenancies, 1)


def months_between(start: date, end: date) -> int:
    """Whole months from one day to another, never below zero."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    return max(0, months)


def by_property(rows: list[TenancyRow]) -> list[LengthByProperty]:
    """The ended tenancies added up per property, the shortest average first."""
    grouped: dict[str, list[TenancyRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    found = [
        LengthByProperty(
            property_code=property_code,
            tenancies=len(items),
            months=sum(item.months for item in items),
            shortest_months=min(item.months for item in items),
            longest_months=max(item.months for item in items),
        )
        for property_code, items in grouped.items()
    ]
    return sorted(found, key=lambda item: (item.average_months, item.property_code))


class TenancyLengthService(AuditedComponent):
    """One query over the leases that ended, measured in whole months."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[TenancyRow]:
        found = self._database.query(
            ENDED_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        )
        rows: list[TenancyRow] = []
        for row in found:
            started = date.fromisoformat(str(row["start_date"]))
            ended_raw = row["terminated_on"] or row["end_date"]
            if ended_raw is None:
                continue
            ended = date.fromisoformat(str(ended_raw))
            rows.append(
                TenancyRow(
                    lease_code=row["lease_code"],
                    property_code=row["property_code"],
                    started_on=started,
                    ended_on=ended,
                    months=months_between(started, ended),
                )
            )
        return rows

    def totals(self, rows: list[TenancyRow]) -> LengthByProperty:
        """The whole book's ended tenancies, so one property compares against the rest."""
        return LengthByProperty(
            property_code="all",
            tenancies=len(rows),
            months=sum(row.months for row in rows),
            shortest_months=min((row.months for row in rows), default=0),
            longest_months=max((row.months for row in rows), default=0),
        )
