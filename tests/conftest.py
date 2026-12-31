"""Shared fixtures: one migrated database, one seeded portfolio, one lease factory."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from desk_day import desk_now
from leasewright.audit import AuditTrail
from leasewright.calendar_math import ProrationBasis
from leasewright.cli.context import AppContext
from leasewright.config import AppConfig, system_today
from leasewright.db.connection import Database
from leasewright.db.migrations import apply_migrations
from leasewright.models.enums import AllocationBasis, ChargeKind
from leasewright.models.lease import Lease
from leasewright.models.portfolio import ChargeCode
from leasewright.store.billing import InvoiceStore
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.deposits import DepositStore
from leasewright.store.lease_terms import EscalationStore, LeaseChargeStore
from leasewright.store.leases import LeaseStore
from leasewright.store.payments import PaymentStore
from leasewright.store.periods import PeriodStore, install_guard
from leasewright.store.portfolio import PartyStore, PropertyStore
from leasewright.store.units import UnitStore

STAMP = "2026-01-01T09:00:00+02:00"
ACTOR = "trial"


@pytest.fixture(autouse=True)
def _desk_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start the desk's clock on the suite's day; a config with its own ``today`` keeps it."""

    def now_date(self: AppConfig) -> date:
        return desk_now().date() if self.today is system_today else self.today()

    def stamp(_self: AppContext) -> str:
        return desk_now().replace(microsecond=0).isoformat()

    monkeypatch.setattr(AppConfig, "now_date", now_date)
    monkeypatch.setattr(AppContext, "stamp", stamp)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database.open(tmp_path / "roll.db")
    apply_migrations(handle)
    yield handle
    handle.close()


@pytest.fixture
def audit(database: Database) -> AuditTrail:
    return AuditTrail(database)


@pytest.fixture
def portfolio(database: Database, audit: AuditTrail) -> dict[str, int]:
    """One property, two units, one tenant and four charge codes."""
    property_row = PropertyStore(database, audit).create(
        actor=ACTOR,
        occurred_at=STAMP,
        code="P1",
        name="Depot",
        street="1 Main",
        city="Springfield",
        country_code="US",
    )
    units = UnitStore(database, audit)
    unit_a = units.create(
        actor=ACTOR,
        occurred_at=STAMP,
        property_id=property_row.id,
        code="A-1",
        area_milli_sqm=100_000,
        market_rent_cents=300_000,
    )
    unit_b = units.create(
        actor=ACTOR,
        occurred_at=STAMP,
        property_id=property_row.id,
        code="A-2",
        area_milli_sqm=250_000,
        market_rent_cents=600_000,
    )
    party = PartyStore(database, audit).create(
        actor=ACTOR, occurred_at=STAMP, code="T1", legal_name="Acme Ltd"
    )
    codes = ChargeCodeStore(database, audit)
    rent = codes.create(
        actor=ACTOR,
        occurred_at=STAMP,
        code="RENT",
        name="Base rent",
        kind=ChargeKind.RENT,
        allocation_basis=AllocationBasis.AREA,
    )
    cam = codes.create(
        actor=ACTOR,
        occurred_at=STAMP,
        code="CAM",
        name="Common area maintenance",
        kind=ChargeKind.CAM,
        allocation_basis=AllocationBasis.AREA,
        taxable=True,
    )
    tax = codes.create(
        actor=ACTOR,
        occurred_at=STAMP,
        code="TAX",
        name="Property tax",
        kind=ChargeKind.TAX,
        allocation_basis=AllocationBasis.AREA,
    )
    return {
        "property": property_row.id,
        "unit_a": unit_a.id,
        "unit_b": unit_b.id,
        "party": party.id,
        "rent": rent.id,
        "cam": cam.id,
        "tax": tax.id,
    }


@pytest.fixture
def charge_codes(
    portfolio: dict[str, int], database: Database, audit: AuditTrail
) -> dict[int, ChargeCode]:
    """The seeded charge codes, keyed by id, for lines that need the whole record."""
    store = ChargeCodeStore(database, audit)
    return {code.id: code for code in store.all()}


@pytest.fixture
def leases(database: Database, audit: AuditTrail) -> LeaseStore:
    return LeaseStore(database, audit)


@pytest.fixture
def escalations(database: Database, audit: AuditTrail) -> EscalationStore:
    return EscalationStore(database, audit)


@pytest.fixture
def lease_charges(database: Database, audit: AuditTrail) -> LeaseChargeStore:
    return LeaseChargeStore(database, audit)


@pytest.fixture
def invoices(database: Database, audit: AuditTrail) -> InvoiceStore:
    return InvoiceStore(database, audit)


@pytest.fixture
def payments(database: Database, audit: AuditTrail) -> PaymentStore:
    return PaymentStore(database, audit)


@pytest.fixture
def deposits(database: Database, audit: AuditTrail) -> DepositStore:
    return DepositStore(database, audit)


@pytest.fixture
def make_lease(leases: LeaseStore, portfolio: dict[str, int]) -> Callable[..., Lease]:
    """Create a lease with sensible defaults for the seeded portfolio."""

    def factory(**overrides: Any) -> Lease:
        payload: dict[str, Any] = {
            "actor": ACTOR,
            "occurred_at": STAMP,
            "code": "L-1",
            "unit_id": portfolio["unit_a"],
            "party_id": portfolio["party"],
            "start_date": date(2026, 1, 1),
            "end_date": date(2026, 12, 31),
            "base_rent_cents": 300_000,
            "proration_basis": ProrationBasis.ACTUAL_ACTUAL,
        }
        payload.update(overrides)
        return leases.create(**payload)

    return factory


@pytest.fixture
def active_lease(make_lease: Callable[..., Lease], leases: LeaseStore) -> Lease:
    created = make_lease()
    return leases.set_status(created.id, "active", actor=ACTOR, occurred_at=STAMP)


@pytest.fixture
def periods(database: Database, audit: AuditTrail) -> PeriodStore:
    """A period store with the closed-month guard installed on the database."""
    store = PeriodStore(database, audit)
    install_guard(database, store)
    return store
