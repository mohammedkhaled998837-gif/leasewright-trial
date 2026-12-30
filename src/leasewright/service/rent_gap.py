"""Where a lease sits against the rent the market asks for its unit.

A rent roll says what the leases bring in. The market rent on each unit says what the same space
would let for today, and the difference between the two is the money a renewal conversation is
about: a lease far under its unit's asking rent is the one worth reopening, and one at or above it
is the one to leave alone. This states the gap per lease and per property, both ways.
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

RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.start_date, l.end_date, "
    "l.base_rent_cents, p.code AS property_code, u.code AS unit_code, "
    "u.market_rent_cents, u.area_milli_sqm, pt.legal_name AS tenant "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, u.code"
)


@dataclass(frozen=True)
class RentGapRow:
    """One running lease, its rent today and the rent its unit asks."""

    lease_code: str
    tenant: str
    property_code: str
    unit_code: str
    rent_cents: Cents
    market_rent_cents: Cents

    @property
    def gap_cents(self) -> Cents:
        return self.market_rent_cents - self.rent_cents

    @property
    def gap_bp(self) -> int:
        """The gap as a share of the rent in force, so a small unit and a large one compare."""
        if self.rent_cents <= 0:
            return 0
        return apply_ratio(10_000, self.gap_cents, self.rent_cents)


@dataclass(frozen=True)
class RentGapBand:
    """One band of shortfall against the asking rent: how many leases and what it costs a month."""

    band: str
    leases: int
    gap_cents: Cents


BANDS = ((0, "at or above market"), (500, "under 5%"), (1000, "5 to 10%"))


def band_for(gap_bp: int) -> str:
    """Which band a lease's shortfall falls in, the ones at market first."""
    for limit, label in BANDS:
        if gap_bp <= limit:
            return label
    return "over 10% under"


@dataclass(frozen=True)
class RentGapTotal:
    property_code: str
    leases: int
    rent_cents: Cents
    market_rent_cents: Cents
    gap_cents: Cents
    under_market: int


class RentGapService(AuditedComponent):
    """The running leases read against the asking rent already stored on their units."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[RentGapRow]:
        leases = self._database.query(
            RUNNING_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        )
        if not leases:
            return []
        readings = CpiStore(self._database, self._audit).readings()
        found: list[RentGapRow] = []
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
            found.append(
                RentGapRow(
                    lease_code=lease["lease_code"],
                    tenant=lease["tenant"],
                    property_code=lease["property_code"],
                    unit_code=lease["unit_code"],
                    rent_cents=rent,
                    market_rent_cents=int(lease["market_rent_cents"] or 0),
                )
            )
        return sorted(found, key=lambda row: (-row.gap_cents, row.property_code, row.unit_code))

    def totals(self, rows: list[RentGapRow]) -> list[RentGapTotal]:
        """The same rows added up per property, which is the number a report quotes."""
        by_property: dict[str, list[RentGapRow]] = {}
        for row in rows:
            by_property.setdefault(row.property_code, []).append(row)
        return [
            RentGapTotal(
                property_code=property_code,
                leases=len(items),
                rent_cents=sum(item.rent_cents for item in items),
                market_rent_cents=sum(item.market_rent_cents for item in items),
                gap_cents=sum(item.gap_cents for item in items),
                under_market=sum(1 for item in items if item.gap_cents > 0),
            )
            for property_code, items in sorted(by_property.items())
        ]


@dataclass(frozen=True)
class TenantRentGap:
    """One tenant's leases added up: what they pay, what the units ask, and the difference."""

    tenant: str
    leases: int
    rent_cents: Cents
    market_rent_cents: Cents

    @property
    def gap_cents(self) -> Cents:
        """Positive when the tenant pays under the market, which is the conversation to have."""
        return self.market_rent_cents - self.rent_cents

    @property
    def gap_bp(self) -> int:
        """The gap as a share of the market rent, so two tenants compare on one scale."""
        if self.market_rent_cents <= 0:
            return 0
        return self.gap_cents * 10_000 // self.market_rent_cents


def by_tenant(rows: list[RentGapRow]) -> list[TenantRentGap]:
    """The gap per tenant, the largest under-market tenant first, which is who to sit with first."""
    grouped: dict[str, list[RentGapRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantRentGap(
                tenant=tenant,
                leases=len(lines),
                rent_cents=sum(line.rent_cents for line in lines),
                market_rent_cents=sum(line.market_rent_cents for line in lines),
            )
            for tenant, lines in grouped.items()
        ),
        key=lambda item: (-item.gap_cents, item.tenant),
    )


def by_band(rows: list[RentGapRow]) -> list[RentGapBand]:
    """The leases banded by how far under the asking rent they sit, at market first."""
    grouped: dict[str, list[RentGapRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.gap_bp), []).append(row)
    order = [label for _, label in BANDS] + ["over 10% under"]
    return [
        RentGapBand(
            band=band,
            leases=len(grouped[band]),
            gap_cents=sum(item.gap_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]
