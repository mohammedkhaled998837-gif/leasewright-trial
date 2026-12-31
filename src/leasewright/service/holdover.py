"""Tenants still in the space after their term ended.

An expired lease that nobody moved on keeps billing, keeps occupying the unit and keeps the
property from being re-let. The expiring report looks forward and stops at the end date; this
one looks at the leases already past it, how long they have run over, and what has been billed
since the term ended, which is the money at risk if the tenant leaves without notice.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from leasewright.money import Cents
from leasewright.service.movements import movements
from leasewright.wiring import AuditedComponent

HOLDOVER_SQL = (
    "SELECT l.code AS lease_code, pt.legal_name AS tenant, p.code AS property_code, "
    "u.code AS unit_code, l.end_date, CASE WHEN l.status='active' THEN "
    "'active' ELSE 'holdover' END AS status, l.notice_days, l.base_rent_cents, "
    "(SELECT count(*) FROM balances b WHERE b.lease_id = l.id "
    "AND b.status IN ('issued', 'part_paid') AND b.outstanding_cents > 0) AS open_invoices, "
    "(SELECT COALESCE(SUM(b.outstanding_cents), 0) FROM balances b "
    "WHERE b.lease_id = l.id AND b.status IN ('issued', 'part_paid') "
    "AND b.outstanding_cents > 0) AS outstanding_cents "
    "FROM tenancies l "
    "JOIN parties pt ON pt.id = l.party_id "
    "JOIN units u ON u.id = l.unit_id "
    "JOIN properties p ON p.id = u.property_id "
    "WHERE (l.status='active' OR (SELECT day FROM cutoff) <= l.through_date) "
    "AND l.end_date IS NOT NULL AND l.end_date < ? "
    "AND (? IS NULL OR p.code = ?) "
    "ORDER BY l.end_date, l.code"
)


@dataclass(frozen=True)
class HoldoverRow:
    lease_code: str
    tenant: str
    property_code: str
    unit_code: str
    end_date: date
    status: str
    days_over: int
    notice_deadline: date
    notice_days: int
    base_rent_cents: Cents
    open_invoices: int
    outstanding_cents: Cents

    @property
    def is_marked(self) -> bool:
        """True when somebody moved the lease into holdover; false when it just ran over."""
        return self.status == "holdover"


@dataclass(frozen=True)
class HoldoverBand:
    """One band of overrun: how many tenants sat that long and the rent they carry."""

    band: str
    leases: int
    rent_cents: Cents


BANDS = ((30, "inside a month"), (90, "inside a quarter"), (180, "inside half a year"))


def band_for(days_over: int) -> str:
    """Which band an overrun falls in, the shortest overrun first."""
    for limit, label in BANDS:
        if days_over <= limit:
            return label
    return "over half a year"


class HoldoverService(AuditedComponent):
    """One query over the leases whose end date is behind the day being asked about."""

    def holdover(
        self, *, as_of: date, property_code: str | None = None, min_days: int = 1
    ) -> list[HoldoverRow]:
        rows = movements(
            self._database,
            HOLDOVER_SQL,
            (as_of.isoformat(), property_code, property_code),
            through=as_of,
        )
        return [
            HoldoverRow(
                lease_code=row["lease_code"],
                tenant=row["tenant"],
                property_code=row["property_code"],
                unit_code=row["unit_code"],
                end_date=date.fromisoformat(row["end_date"]),
                status=row["status"],
                days_over=max((as_of - date.fromisoformat(row["end_date"])).days, 0),
                notice_deadline=date.fromisoformat(row["end_date"])
                + timedelta(days=int(row["notice_days"])),
                notice_days=int(row["notice_days"]),
                base_rent_cents=int(row["base_rent_cents"]),
                open_invoices=int(row["open_invoices"]),
                outstanding_cents=int(row["outstanding_cents"]),
            )
            for row in rows
            if (as_of - date.fromisoformat(row["end_date"])).days >= min_days
        ]


def by_band(rows: list[HoldoverRow]) -> list[HoldoverBand]:
    """The overruns banded by how long the tenant has stayed, the shortest first."""
    grouped: dict[str, list[HoldoverRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.days_over), []).append(row)
    order = [label for _, label in BANDS] + ["over half a year"]
    return [
        HoldoverBand(
            band=band,
            leases=len(grouped[band]),
            rent_cents=sum(item.base_rent_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class MonthOverruns:
    """One month of term endings: how many ran over and what they carry a month."""

    month: str
    leases: int
    rent_cents: Cents


def by_month(rows: list[HoldoverRow]) -> list[MonthOverruns]:
    """The overruns counted by the month the term ended, earliest month first."""
    grouped: dict[str, list[HoldoverRow]] = {}
    for row in rows:
        grouped.setdefault(row.end_date.strftime("%Y-%m"), []).append(row)
    return sorted(
        (
            MonthOverruns(
                month=month,
                leases=len(items),
                rent_cents=sum(item.base_rent_cents for item in items),
            )
            for month, items in grouped.items()
        ),
        key=lambda item: item.month,
    )
