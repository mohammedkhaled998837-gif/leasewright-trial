"""How many months of rent each lease's deposit and guarantee would cover.

A deposit of one month's rent and a guarantee of nothing is a different risk from the same deposit
behind a guarantee of six, and neither number on its own says which lease is thin. This divides what
covers a lease by the rent it carries and states the cover in months, per lease, so the ones below
the policy the office works to are named rather than added up by hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from leasewright.domain.escalations import build_schedule, rent_on
from leasewright.errors import RuleViolation
from leasewright.money import Cents
from leasewright.store.cpi import CpiStore
from leasewright.store.deposits import DepositStore
from leasewright.store.guarantees import GuarantorStore
from leasewright.store.lease_terms import EscalationStore
from leasewright.wiring import AuditedComponent

RUNNING_SQL = (
    "SELECT l.id AS lease_id, l.code AS lease_code, l.start_date, l.end_date, l.base_rent_cents, "
    "p.code AS property_code, pt.legal_name AS tenant "
    "FROM leases l JOIN units u ON u.id = l.unit_id JOIN properties p ON p.id = u.property_id "
    "JOIN parties pt ON pt.id = l.party_id "
    "WHERE l.status IN ('active', 'holdover') AND l.start_date <= ? "
    "AND (l.end_date IS NULL OR l.end_date >= ?) AND (? IS NULL OR p.code = ?) "
    "ORDER BY p.code, l.code"
)

DEFAULT_POLICY_MONTHS = 2
MONTHS_BP = 10_000


@dataclass(frozen=True)
class CoverageRow:
    """One lease: what covers it, what it carries a month, and the cover in months."""

    lease_code: str
    tenant: str
    property_code: str
    rent_cents: Cents
    deposit_cents: Cents
    guarantee_cents: Cents
    cover_months_bp: int

    @property
    def covered_cents(self) -> Cents:
        return self.deposit_cents + self.guarantee_cents

    @property
    def is_thin(self) -> bool:
        """Cover below the policy the office works to, stated as a whole number of months."""
        return self.cover_months_bp < DEFAULT_POLICY_MONTHS * MONTHS_BP


@dataclass(frozen=True)
class CoverageTotal:
    """One property's cover: the rent it carries, what sits behind it, and the thin leases."""

    property_code: str
    leases: int
    thin: int
    rent_cents: Cents
    covered_cents: Cents


class CoverageService(AuditedComponent):
    """The running leases, with the ledger and the guarantees that sit behind each one."""

    def rows(self, *, as_of: date, property_code: str | None = None) -> list[CoverageRow]:
        deposits = DepositStore(self._database, self._audit)
        guarantees = GuarantorStore(self._database, self._audit)
        readings = CpiStore(self._database, self._audit).readings()
        found: list[CoverageRow] = []
        for lease in self._database.query(
            RUNNING_SQL, (as_of.isoformat(), as_of.isoformat(), property_code, property_code)
        ):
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
            deposit = deposits.ledger(int(lease["lease_id"])).held_cents
            guarantee = sum(
                item.cap_cents or 0
                for item in guarantees.all(int(lease["lease_id"]))
                if item.cap_cents is not None
            )
            covered = deposit + guarantee
            found.append(
                CoverageRow(
                    lease_code=lease["lease_code"],
                    tenant=lease["tenant"],
                    property_code=lease["property_code"],
                    rent_cents=rent,
                    deposit_cents=deposit,
                    guarantee_cents=guarantee,
                    cover_months_bp=0 if rent <= 0 else covered * MONTHS_BP // rent,
                )
            )
        return sorted(found, key=lambda row: (row.cover_months_bp, row.lease_code))

    def by_property(self, rows: list[CoverageRow]) -> list[CoverageTotal]:
        """The cover added up per property, which is where the policy is set."""
        grouped: dict[str, list[CoverageRow]] = {}
        for row in rows:
            grouped.setdefault(row.property_code, []).append(row)
        return [
            CoverageTotal(
                property_code=property_code,
                leases=len(items),
                thin=sum(1 for item in items if item.is_thin),
                rent_cents=sum(item.rent_cents for item in items),
                covered_cents=sum(item.covered_cents for item in items),
            )
            for property_code, items in sorted(grouped.items())
        ]


@dataclass(frozen=True)
class CoverBand:
    """One band of cover in months: how many leases sit in it and the rent they carry."""

    band: str
    leases: int
    thin: int
    rent_cents: Cents


BANDS = ((0, "no cover"), (1_000, "under a month"), (3_000, "under a quarter"))


def band_for(cover_months_bp: int) -> str:
    """Which band a lease's cover falls in, the thinnest first."""
    for limit, label in BANDS:
        if cover_months_bp <= limit:
            return label
    return "a quarter and over"


def by_band(rows: list[CoverageRow]) -> list[CoverBand]:
    """The leases banded by the cover behind them, the thinnest first."""
    grouped: dict[str, list[CoverageRow]] = {}
    for row in rows:
        grouped.setdefault(band_for(row.cover_months_bp), []).append(row)
    order = [label for _, label in BANDS] + ["a quarter and over"]
    return [
        CoverBand(
            band=band,
            leases=len(grouped[band]),
            thin=sum(1 for item in grouped[band] if item.is_thin),
            rent_cents=sum(item.rent_cents for item in grouped[band]),
        )
        for band in order
        if band in grouped
    ]


@dataclass(frozen=True)
class TenantCover:
    """One tenant's cover: how many leases, the thinnest cover among them, and the rent behind."""

    tenant: str
    leases: int
    thin: int
    thinnest_months_bp: int
    rent_cents: Cents


def by_tenant(rows: list[CoverageRow]) -> list[TenantCover]:
    """The cover added up per tenant, the thinnest cover first."""
    grouped: dict[str, list[CoverageRow]] = {}
    for row in rows:
        grouped.setdefault(row.tenant, []).append(row)
    return sorted(
        (
            TenantCover(
                tenant=tenant,
                leases=len(items),
                thin=sum(1 for item in items if item.is_thin),
                thinnest_months_bp=min(item.cover_months_bp for item in items),
                rent_cents=sum(item.rent_cents for item in items),
            )
            for tenant, items in grouped.items()
        ),
        key=lambda item: (item.thinnest_months_bp, item.tenant),
    )
