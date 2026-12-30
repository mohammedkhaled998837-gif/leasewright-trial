"""How much rent rolls off each year: the ladder a portfolio is refinanced against.

A list of expiring leases says which tenancies end soon. A lender asks a different question:
how much of the rent on the roll today stops on its own in each of the coming years, and what
share of the whole that is. This buckets the running leases by the year their term ends, prices
each bucket at the rent in force on the day asked about, and states the share.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.domain.escalations import build_schedule, rent_on
from leasewright.errors import RuleViolation
from leasewright.money import Cents, apply_ratio
from leasewright.store.cpi import CpiStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.wiring import AuditedComponent

OPEN_ENDED = "open ended"

RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.start_date, l.end_date, "
    "l.base_rent_cents, p.code AS property_code, pt.legal_name AS tenant "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY l.end_date, l.code"
)


@dataclass(frozen=True)
class ExpiryBucket:
    """One year's roll-off: the leases that end in it and the rent they carry today."""

    year: str
    leases: int
    rent_cents: Cents
    share_bp: int


@dataclass(frozen=True)
class ExpiryRow:
    """One running lease and the year its rent stops, for the drill-down under the ladder."""

    lease_code: str
    tenant: str
    property_code: str
    ends_on: date | None
    year: str
    rent_cents: Cents


@dataclass(frozen=True)
class ExpiryProperty:
    """The same roll-off read per property, which is how a portfolio is planned."""

    property_code: str
    leases: int
    rent_cents: Cents
    share_bp: int


class ExpiryLadderService(AuditedComponent):
    """The running leases read twice: once per lease, once bucketed by the year they end."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[ExpiryRow]:
        leases = self._database.query(
            RUNNING_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        )
        if not leases:
            return []
        readings = CpiStore(self._database, self._audit).readings()
        found: list[ExpiryRow] = []
        for lease in leases:
            schedule = build_schedule(
                lease_code=lease["lease_code"],
                start_date=date.fromisoformat(lease["start_date"]),
                base_rent_cents=int(lease["base_rent_cents"]),
                escalations=EscalationStore(self._database, self._audit).all(
                    int(lease["lease_id"])
                ),
                term_end=None
                if lease["end_date"] is None
                else date.fromisoformat(lease["end_date"]),
                cpi_readings=readings,
            )
            try:
                rent = rent_on(schedule, as_of)
            except RuleViolation:
                rent = int(lease["base_rent_cents"])
            ends_on = None if lease["end_date"] is None else date.fromisoformat(lease["end_date"])
            found.append(
                ExpiryRow(
                    lease_code=lease["lease_code"],
                    tenant=lease["tenant"],
                    property_code=lease["property_code"],
                    ends_on=ends_on,
                    year=OPEN_ENDED if ends_on is None else str(ends_on.year),
                    rent_cents=rent,
                )
            )
        return found

    def ladder(self, rows: list[ExpiryRow]) -> list[ExpiryBucket]:
        """The rows bucketed by the year their rent stops, with each bucket's share of the roll."""
        total = sum(row.rent_cents for row in rows)
        buckets: dict[str, list[ExpiryRow]] = {}
        for row in rows:
            buckets.setdefault(row.year, []).append(row)
        return [
            ExpiryBucket(
                year=year,
                leases=len(items),
                rent_cents=sum(item.rent_cents for item in items),
                share_bp=0
                if total <= 0
                else apply_ratio(10_000, sum(item.rent_cents for item in items), total),
            )
            for year, items in sorted(buckets.items())
        ]

    def by_property(self, rows: list[ExpiryRow]) -> list[ExpiryProperty]:
        """The rows added up per property, with each property's share of the roll."""
        total = sum(row.rent_cents for row in rows)
        grouped: dict[str, list[ExpiryRow]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            ExpiryProperty(
                property_code=property_code,
                leases=len(items),
                rent_cents=sum(item.rent_cents for item in items),
                share_bp=0
                if total <= 0
                else apply_ratio(10_000, sum(item.rent_cents for item in items), total),
            )
            for property_code, items in sorted(grouped.items())
        ]


@dataclass(frozen=True)
class TenantExpiry:
    """One tenant's roll-off: how many leases stop and the rent that stops with them."""

    tenant: str
    leases: int
    rent_cents: Cents


def by_tenant(rows: list[ExpiryRow]) -> list[TenantExpiry]:
    """The roll-off added up per tenant, the most rent stopping first."""
    grouped: dict[str, list[ExpiryRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantExpiry(
                tenant=tenant,
                leases=len(items),
                rent_cents=sum(item.rent_cents for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (-item.rent_cents, item.tenant),
    )


@dataclass(frozen=True)
class MonthExpiry:
    """One month's roll-off: how many leases stop and the rent that stops with them."""

    period: str
    leases: int
    rent_cents: Cents


def by_month(rows: list[ExpiryRow]) -> list[MonthExpiry]:
    """The roll-off added up per month a lease ends in, the soonest month first."""
    grouped: dict[str, list[ExpiryRow]] = {}
    for row in rows:
        if row.ends_on is None:
            continue
        grouped.setdefault(row.ends_on.strftime("%Y-%m"), []).append(row)
    return [
        MonthExpiry(
            period=period,
            leases=len(items),
            rent_cents=sum(item.rent_cents for item in items),
        )
        for period, items in sorted(grouped.items())
    ]
