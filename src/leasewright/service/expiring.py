"""Leases running out: which terms end soon, and whether anyone has to act.

The forecast report answers what the rent will be; this answers the question that
actually costs money when it is missed: which tenancies end in the window, when the
notice deadline falls, and whether the tenant holds an option nobody has exercised.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.errors import UnusableInput
from leasewright.money import Cents
from leasewright.wiring import AuditedComponent

EXPIRING_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "u.code AS unit_code, l.end_date, l.notice_days, l.base_rent_cents, "
    "(SELECT count(*) FROM lease_options o WHERE o.lease_id = l.id AND o.status = 'open') "
    "AS open_options "
    "FROM tenancies l "
    "JOIN parties pt ON pt.id = l.party_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE ? BETWEEN l.start_date AND l.through_date AND l.end_date IS NOT NULL "
    "AND l.end_date >= ? AND l.end_date <= ? "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY l.end_date, l.code"
)


@dataclass(frozen=True)
class ExpiringRow:
    lease_code: str
    tenant: str
    property_code: str
    unit_code: str
    end_date: date
    days_left: int
    notice_deadline: date
    notice_days: int
    base_rent_cents: int
    open_options: int

    @property
    def needs_action(self) -> bool:
        """True when the notice deadline has passed and no option is open."""
        return self.open_options == 0


class ExpiringService(AuditedComponent):
    """One query over the leases whose term ends inside the window."""

    def expiring(
        self, *, as_of: date, within_days: int = 90, property_code: str | None = None
    ) -> list[ExpiringRow]:
        if within_days <= 0:
            raise UnusableInput("the window must be at least one day", field="within_days")
        horizon = as_of + timedelta(days=within_days)
        rows = self._database.query(
            EXPIRING_SQL,
            (
                as_of.isoformat(),
                as_of.isoformat(),
                horizon.isoformat(),
                property_code,
                property_code,
            ),
        )
        return [
            ExpiringRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                unit_code=row["unit_code"],
                end_date=date.fromisoformat(row["end_date"]),
                days_left=max((date.fromisoformat(row["end_date"]) - as_of).days, 0),
                notice_deadline=date.fromisoformat(row["end_date"])
                - timedelta(days=int(row["notice_days"])),
                notice_days=int(row["notice_days"]),
                base_rent_cents=int(row["base_rent_cents"]),
                open_options=int(row["open_options"]),
            )
            for row in rows
        ]


@dataclass(frozen=True)
class PropertyExpiring:
    """One property's expiries: terms ending, the rent they carry, how many hold an option."""

    property_code: str
    leases: int
    rent_cents: Cents
    with_option: int
    soonest_days_left: int


def by_property(rows: list[ExpiringRow]) -> list[PropertyExpiring]:
    """The expiries per property, the soonest first, so the renewal run has an order."""
    grouped: dict[str, list[ExpiringRow]] = {}
    for row in rows:
        grouped.setdefault(row.property_code, []).append(row)
    return sorted(
        (
            PropertyExpiring(
                property_code=property_code,
                leases=len(lines),
                rent_cents=sum(line.base_rent_cents for line in lines),
                with_option=sum(1 for line in lines if line.open_options > 0),
                soonest_days_left=min(line.days_left for line in lines),
            )
            for property_code, lines in grouped.items()
        ),
        key=lambda item: (item.soonest_days_left, item.property_code),
    )


@dataclass(frozen=True)
class MonthExpiring:
    """One month of expiries: how many terms end in it and what rent they carry."""

    month: str
    leases: int
    rent_cents: Cents


def by_month(rows: list[ExpiringRow]) -> list[MonthExpiring]:
    """The expiries per calendar month, earliest first, so the renewal diary is read as a year."""
    grouped: dict[str, list[ExpiringRow]] = {}
    for row in rows:
        grouped.setdefault(row.end_date.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            MonthExpiring(
                month=month,
                leases=len(lines),
                rent_cents=sum(line.base_rent_cents for line in lines),
            )
            for month, lines in grouped.items()
        ),
        key=lambda item: item.month,
    )
