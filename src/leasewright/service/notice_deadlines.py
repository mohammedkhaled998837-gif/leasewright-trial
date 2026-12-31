"""Leases whose notice date is close: the last day to give notice, and how long is left.

Every term carries a notice period, and the deadline it creates is the day the office has to decide:
give notice, or accept the renewal the lease already offers. Miss it and the lease rolls on the
terms it had. This states, per lease, the last day to act and how many days are left, so the
decision is made against a date rather than remembered from a diary.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.errors import UnusableInput
from leasewright.wiring import AuditedComponent

DECIDING_SQL = (
    "SELECT l.code AS lease_code, l.start_date, l.end_date, l.notice_days, "
    "pt.legal_name AS tenant, p.code AS property_code "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date AND l.end_date IS NOT "
    "NULL AND l.end_date >= ? "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY l.end_date, l.code"
)

DEFAULT_HORIZON_DAYS = 90
THIS_MONTH_DAYS = 30


@dataclass(frozen=True)
class NoticeRow:
    """One lease's decision: the last day to act, and how long is left to act on it."""

    lease_code: str
    tenant: str
    property_code: str
    end_date: date
    notice_days: int
    decide_by: date
    days_left: int

    @property
    def is_past_due(self) -> bool:
        """The last day to serve notice has gone, so the lease rolls on unless someone acts."""
        return self.days_left < 0

    @property
    def is_this_month(self) -> bool:
        return 0 <= self.days_left <= THIS_MONTH_DAYS


class NoticeDeadlineService(AuditedComponent):
    """The running leases that end, read against the notice period each one carries."""

    def rows(
        self,
        *,
        as_of: date,
        within_days: int = DEFAULT_HORIZON_DAYS,
        property_code: str | None = None,
    ) -> list[NoticeRow]:
        """The leases whose notice date falls inside the horizon, or has gone by."""
        if within_days < 0:
            raise UnusableInput("a horizon cannot be negative", field="within_days")
        horizon = as_of + timedelta(days=within_days)
        found: list[NoticeRow] = []
        for row in self._database.query(
            DECIDING_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        ):
            end_date = date.fromisoformat(row["end_date"])
            notice_days = int(row["notice_days"])
            decide_by = end_date - timedelta(days=notice_days)
            if decide_by > horizon:
                continue
            found.append(
                NoticeRow(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    end_date=end_date,
                    notice_days=notice_days,
                    decide_by=decide_by,
                    days_left=(decide_by - as_of).days,
                )
            )
        return sorted(found, key=lambda item: (item.days_left, item.lease_code))

    def totals(self, rows: list[NoticeRow]) -> tuple[int, int, int]:
        """How many decisions, how many are already late, and how many fall inside the month."""
        return (
            len(rows),
            sum(1 for row in rows if row.is_past_due),
            sum(1 for row in rows if row.is_this_month),
        )


@dataclass(frozen=True)
class PropertyNotices:
    """One property's decisions: how many leases must be answered, and how many are already late."""

    property_code: str
    leases: int
    past_due: int
    soonest_days_left: int


@dataclass(frozen=True)
class NoticeBand:
    """One band of days left to decide: how many leases fall in it and what is past due."""

    band: str
    leases: int
    past_due: int


BANDS = ((-1, "already gone"), (0, "today"), (7, "inside a week"), (30, "inside a month"))


def band_for(days_left: int) -> str:
    """Which band a deadline falls in, the ones already gone first."""
    for limit, label in BANDS:
        if days_left <= limit:
            return label
    return "later in the horizon"


@dataclass(frozen=True)
class MonthNotices:
    """One month's decisions: how many fall due and the earliest of them."""

    month: str
    leases: int
    past_due: int
    soonest_days_left: int


def by_month(rows: list[NoticeRow]) -> list[MonthNotices]:
    """The notice decisions per month they must be taken in, earliest month first."""
    grouped: dict[str, list[NoticeRow]] = {}
    for row in rows:
        grouped.setdefault(row.decide_by.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            MonthNotices(
                month=month,
                leases=len(items),
                past_due=sum(1 for item in items if item.days_left < 0),
                soonest_days_left=min(item.days_left for item in items),
            )
            for month, items in grouped.items()
        ),
        key=lambda item: item.month,
    )


def by_property(rows: list[NoticeRow]) -> list[PropertyNotices]:
    """The notice decisions per property, the one with the earliest deadline first."""
    grouped: dict[str, list[NoticeRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyNotices(
                property_code=property_code,
                leases=len(lines),
                past_due=sum(1 for line in lines if line.is_past_due),
                soonest_days_left=min(line.days_left for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (item.soonest_days_left, item.property_code),
    )


def by_band(rows: list[NoticeRow]) -> list[NoticeBand]:
    """The decisions banded by how long is left to act, the ones already gone first."""
    grouped: dict[str, list[NoticeRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.days_left), []).append(row)
    order = [label for _, label in BANDS] + ["later in the horizon"]
    return [
        NoticeBand(
            band=band,
            leases=len(grouped[band]),
            past_due=sum(1 for item in grouped[band] if item.days_left < 0),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class TenantNotices:
    """One tenant's decisions: how many and how long is left on the nearest."""

    tenant: str
    leases: int
    past_due: int
    soonest_days_left: int


def by_tenant(rows: list[NoticeRow]) -> list[TenantNotices]:
    """The notice decisions per tenant, the one with the earliest deadline first."""
    grouped: dict[str, list[NoticeRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantNotices(
                tenant=tenant,
                leases=len(items),
                past_due=sum(1 for item in items if item.days_left < 0),
                soonest_days_left=min(item.days_left for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (item.soonest_days_left, item.tenant),
    )
