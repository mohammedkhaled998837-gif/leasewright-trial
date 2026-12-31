"""The notices a landlord has to serve, and the day each one falls due.

A lease with a notice period ends on a date nobody chooses at the time: the decision has to be
taken ``notice_days`` before it, and missing that day rolls the tenancy over by itself. Nothing on
the roll states the day a decision is due, so a manager counting backwards by hand is how a
renewal gets missed. This walks the running leases and states the deadline each one carries, which
is the worklist a portfolio is managed from rather than a list of end dates.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.wiring import AuditedComponent

RUNNING_SQL = (
    "SELECT l.code AS lease_code, l.start_date, l.end_date, l.notice_days, "
    "p.code AS property_code, u.code AS unit_code, pt.legal_name AS tenant "
    "FROM tenancies l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date AND l.end_date IS NOT NULL "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY l.end_date, l.code"
)


@dataclass(frozen=True)
class NoticeRow:
    """One lease and the day its notice has to be served by, with what is left of the time."""

    lease_code: str
    tenant: str
    property_code: str
    unit_code: str
    ends_on: date
    notice_days: int
    notice_by: date
    days_left: int

    @property
    def is_overdue(self) -> bool:
        return self.days_left < 0


class NoticeService(AuditedComponent):
    """One query and one subtraction: the deadline is the end date less the notice period."""

    def notices(
        self,
        *,
        as_of: date,
        from_date: date | None = None,
        to_date: date | None = None,
        property_code: str | None = None,
    ) -> list[NoticeRow]:
        found: list[NoticeRow] = []
        for row in self._database.query(
            RUNNING_SQL, (as_of.isoformat(), property_code, property_code)
        ):
            ends_on = date.fromisoformat(row["end_date"])
            notice_days = int(row["notice_days"] or 0)
            notice_by = ends_on - timedelta(days=notice_days)
            if from_date is not None and notice_by < from_date:
                continue
            if to_date is not None and notice_by > to_date:
                continue
            found.append(
                NoticeRow(
                    lease_code=row["lease_code"],
                    tenant=row["tenant"],
                    property_code=row["property_code"],
                    unit_code=row["unit_code"],
                    ends_on=ends_on,
                    notice_days=notice_days,
                    notice_by=notice_by,
                    days_left=(notice_by - as_of).days,
                )
            )
        return sorted(found, key=lambda item: (item.notice_by, item.lease_code))


@dataclass(frozen=True)
class PropertyNoticeDates:
    """One property's notice dates in the window: how many, and how many are already overdue."""

    property_code: str
    leases: int
    overdue: int
    soonest_days_left: int


def by_property(rows: list[NoticeRow]) -> list[PropertyNoticeDates]:
    """The notice dates per property, the property with the earliest deadline first."""
    grouped: dict[str, list[NoticeRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyNoticeDates(
                property_code=property_code,
                leases=len(lines),
                overdue=sum(1 for line in lines if line.is_overdue),
                soonest_days_left=min(line.days_left for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (item.soonest_days_left, item.property_code),
    )


@dataclass(frozen=True)
class TenantNoticeDates:
    """One tenant's notice dates in the window: how many, and how many are already overdue."""

    tenant: str
    leases: int
    overdue: int
    soonest_days_left: int


def by_tenant(rows: list[NoticeRow]) -> list[TenantNoticeDates]:
    """The notice dates per tenant, the earliest deadline first, so the call order is set."""
    grouped: dict[str, list[NoticeRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantNoticeDates(
                tenant=tenant,
                leases=len(lines),
                overdue=sum(1 for line in lines if line.is_overdue),
                soonest_days_left=min(line.days_left for line in lines),
            )
            for tenant, lines in grouped.items()
        ),
        key=lambda item: (item.soonest_days_left, item.tenant),
    )


@dataclass(frozen=True)
class MonthNoticeDates:
    """One month of notice dates: how many leases fall due in it and what they are worth."""

    month: str
    leases: int
    overdue: int


def by_month(rows: list[NoticeRow]) -> list[MonthNoticeDates]:
    """The notice dates per calendar month, earliest month first, so the year is read as a diary."""
    grouped: dict[str, list[NoticeRow]] = {}
    for row in rows:
        grouped.setdefault(row.notice_by.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            MonthNoticeDates(
                month=month,
                leases=len(lines),
                overdue=sum(1 for line in lines if line.is_overdue),
            )
            for month, lines in grouped.items()
        ),
        key=lambda item: item.month,
    )


@dataclass(frozen=True)
class PeriodNoticeDates:
    """One quarter of notice dates: how many leases fall due in it and how many are overdue."""

    period: str
    leases: int
    overdue: int


def by_quarter(rows: list[NoticeRow]) -> list[PeriodNoticeDates]:
    """The notice dates per calendar quarter, earliest quarter first, so the year is a diary."""
    grouped: dict[str, list[NoticeRow]] = {}
    for row in rows:
        quarter = (row.notice_by.month - 1) // 3 + 1
        grouped.setdefault(f"{row.notice_by.year}-Q{quarter}", []).append(row)
    return sorted(
        (
            PeriodNoticeDates(
                period=period,
                leases=len(lines),
                overdue=sum(1 for line in lines if line.is_overdue),
            )
            for period, lines in grouped.items()
        ),
        key=lambda item: item.period,
    )
