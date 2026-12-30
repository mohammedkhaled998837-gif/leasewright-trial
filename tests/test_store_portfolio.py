"""Portfolio stores: creation, auditing, allowlisted updates and lookups."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from leasewright.audit import AuditTrail
from leasewright.db.connection import Database
from leasewright.db.migrations import apply_migrations
from leasewright.errors import Conflict, EnvironmentProblem, NotFound, UnusableInput
from leasewright.models.enums import AllocationBasis, ChargeKind, UnitStatus
from leasewright.store.base import apply_updates, as_text
from leasewright.store.charge_codes import ChargeCodeStore
from leasewright.store.portfolio import PartyStore, PropertyStore
from leasewright.store.units import UnitStore

STAMP = "2026-01-01T09:00:00+02:00"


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
def properties(database: Database, audit: AuditTrail) -> PropertyStore:
    return PropertyStore(database, audit)


@pytest.fixture
def property_id(properties: PropertyStore) -> int:
    created = properties.create(
        actor="trial",
        occurred_at=STAMP,
        code="P1",
        name="Depot",
        street="1 Main",
        city="Springfield",
        country_code="us",
    )
    return created.id


def test_create_property_normalises_and_audits(
    properties: PropertyStore, audit: AuditTrail
) -> None:
    created = properties.create(
        actor="trial",
        occurred_at=STAMP,
        code=" P1 ",
        name="Depot",
        street="1 Main",
        city="Springfield",
        country_code="us",
    )
    assert created.code == "P1"
    assert created.country_code == "US"
    entries = audit.history("property", created.id)
    assert [entry.action for entry in entries] == ["property.create"]
    assert entries[0].actor == "trial"


def test_get_and_by_code_round_trip(properties: PropertyStore, property_id: int) -> None:
    assert properties.get(property_id).name == "Depot"
    assert properties.by_code("P1").id == property_id


def test_missing_property_is_a_typed_not_found(properties: PropertyStore) -> None:
    with pytest.raises(NotFound):
        properties.get(999)
    with pytest.raises(NotFound):
        properties.by_code("nope")


def test_duplicate_property_code_is_refused(properties: PropertyStore, property_id: int) -> None:
    with pytest.raises(EnvironmentProblem):
        properties.create(
            actor="trial",
            occurred_at=STAMP,
            code="P1",
            name="Depot two",
            street="2 Main",
            city="Springfield",
            country_code="US",
        )


def test_update_refuses_an_unknown_field(properties: PropertyStore, property_id: int) -> None:
    with pytest.raises(UnusableInput):
        properties.update(property_id, {"rent": 1}, actor="trial", occurred_at=STAMP)


def test_update_refuses_an_empty_change_set(properties: PropertyStore, property_id: int) -> None:
    with pytest.raises(UnusableInput):
        properties.update(property_id, {}, actor="trial", occurred_at=STAMP)


def test_update_stamps_and_audits(
    properties: PropertyStore, audit: AuditTrail, property_id: int
) -> None:
    updated = properties.update(
        property_id,
        {"name": "Depot North"},
        actor="trial",
        occurred_at="2026-02-01T09:00:00+02:00",
    )
    assert updated.name == "Depot North"
    assert updated.updated_at == "2026-02-01T09:00:00+02:00"
    assert [entry.action for entry in audit.history("property", property_id)] == [
        "property.create",
        "property.update",
    ]


def test_update_on_a_missing_row_is_not_found(properties: PropertyStore) -> None:
    with pytest.raises(NotFound):
        properties.update(999, {"name": "x"}, actor="trial", occurred_at=STAMP)


def test_update_conflict_when_the_row_vanishes_mid_transaction(
    database: Database, audit: AuditTrail, property_id: int
) -> None:
    with pytest.raises(Conflict), database.transaction():
        apply_updates(
            database,
            table="properties",
            entity="property",
            entity_id=999,
            changes={"name": "x"},
            coercers={"name": as_text},
            stamp=STAMP,
        )


def test_list_is_ordered_and_paginated(properties: PropertyStore) -> None:
    for code in ("P3", "P1", "P2"):
        properties.create(
            actor="trial",
            occurred_at=STAMP,
            code=code,
            name=code,
            street="1 Main",
            city="Springfield",
            country_code="US",
        )
    assert [item.code for item in properties.all()] == ["P1", "P2", "P3"]
    assert [item.code for item in properties.all(limit=1, offset=1)] == ["P2"]
    assert properties.count() == 3


def test_list_refuses_an_out_of_range_limit(properties: PropertyStore) -> None:
    with pytest.raises(UnusableInput):
        properties.all(limit=0)
    with pytest.raises(UnusableInput):
        properties.all(offset=-1)


def test_unit_creation_requires_a_real_property(database: Database, audit: AuditTrail) -> None:
    units = UnitStore(database, audit)
    with pytest.raises(NotFound):
        units.create(
            actor="trial",
            occurred_at=STAMP,
            property_id=42,
            code="A-1",
            area_milli_sqm=100_000,
            market_rent_cents=100_000,
        )


def test_unit_refuses_a_non_positive_area(
    database: Database, audit: AuditTrail, property_id: int
) -> None:
    units = UnitStore(database, audit)
    with pytest.raises(UnusableInput):
        units.create(
            actor="trial",
            occurred_at=STAMP,
            property_id=property_id,
            code="A-1",
            area_milli_sqm=0,
            market_rent_cents=100_000,
        )


def test_unit_status_can_be_changed(
    database: Database, audit: AuditTrail, property_id: int
) -> None:
    units = UnitStore(database, audit)
    created = units.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=property_id,
        code="A-1",
        area_milli_sqm=100_000,
        market_rent_cents=100_000,
    )
    assert created.status is UnitStatus.VACANT
    updated = units.update(created.id, {"status": "occupied"}, actor="trial", occurred_at=STAMP)
    assert updated.status is UnitStatus.OCCUPIED


def test_unit_update_refuses_a_typo_status(
    database: Database, audit: AuditTrail, property_id: int
) -> None:
    units = UnitStore(database, audit)
    created = units.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=property_id,
        code="A-1",
        area_milli_sqm=100_000,
        market_rent_cents=100_000,
    )
    with pytest.raises(UnusableInput):
        units.update(created.id, {"status": "ocupied"}, actor="trial", occurred_at=STAMP)


def test_unit_filters_and_order(database: Database, audit: AuditTrail, property_id: int) -> None:
    units = UnitStore(database, audit)
    for code, area in (("A-2", 200_000), ("A-1", 100_000)):
        units.create(
            actor="trial",
            occurred_at=STAMP,
            property_id=property_id,
            code=code,
            area_milli_sqm=area,
            market_rent_cents=100_000,
        )
    assert [unit.code for unit in units.all(property_id=property_id)] == ["A-1", "A-2"]
    assert [unit.code for unit in units.all(order_by="area_milli_sqm")] == ["A-1", "A-2"]
    assert units.all(status=UnitStatus.OCCUPIED) == []


def test_unit_order_by_refuses_an_unknown_column(database: Database, audit: AuditTrail) -> None:
    with pytest.raises(UnusableInput):
        UnitStore(database, audit).all(order_by="code; DROP TABLE units")


def test_unit_search_escapes_like_wildcards(
    database: Database, audit: AuditTrail, property_id: int
) -> None:
    units = UnitStore(database, audit)
    units.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=property_id,
        code="A%1",
        area_milli_sqm=100_000,
        market_rent_cents=100_000,
    )
    units.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=property_id,
        code="B-1",
        area_milli_sqm=100_000,
        market_rent_cents=100_000,
    )
    assert [unit.code for unit in units.search("%")] == ["A%1"]


def test_party_round_trip(database: Database, audit: AuditTrail) -> None:
    parties = PartyStore(database, audit)
    created = parties.create(
        actor="trial", occurred_at=STAMP, code="T1", legal_name="Acme Ltd", email="ops@acme.test"
    )
    assert parties.by_code("T1").id == created.id
    assert parties.get(created.id).email == "ops@acme.test"
    assert len(parties.all()) == 1


def test_charge_code_round_trip(database: Database, audit: AuditTrail) -> None:
    codes = ChargeCodeStore(database, audit)
    created = codes.create(
        actor="trial",
        occurred_at=STAMP,
        code="RENT",
        name="Base rent",
        kind=ChargeKind.RENT,
        allocation_basis=AllocationBasis.AREA,
        taxable=False,
    )
    assert created.kind is ChargeKind.RENT
    assert codes.by_code("RENT").id == created.id
    assert [code.code for code in codes.all()] == ["RENT"]


def test_audit_entry_needs_a_transaction(database: Database) -> None:
    audit = AuditTrail(database)
    with pytest.raises(UnusableInput):
        audit.record(
            actor="trial",
            action="property.create",
            entity="property",
            entity_id=1,
            occurred_at=STAMP,
        )


def test_audit_refuses_a_blank_actor(database: Database) -> None:
    audit = AuditTrail(database)
    with database.transaction(), pytest.raises(UnusableInput):
        audit.record(
            actor="  ",
            action="property.create",
            entity="property",
            entity_id=1,
            occurred_at=STAMP,
        )


def test_audit_recent_returns_newest_first(database: Database, properties: PropertyStore) -> None:
    properties.create(
        actor="trial",
        occurred_at=STAMP,
        code="P1",
        name="Depot",
        street="1 Main",
        city="Springfield",
        country_code="US",
    )
    properties.create(
        actor="trial",
        occurred_at=STAMP,
        code="P2",
        name="Annex",
        street="2 Main",
        city="Springfield",
        country_code="US",
    )
    entries = AuditTrail(database).recent()
    assert entries[0].details["code"] == "P2"


def test_dates_are_stored_as_iso_text(properties: PropertyStore, property_id: int) -> None:
    # The store never accepts a date object where a timestamp string belongs.
    with pytest.raises(UnusableInput):
        properties.update(
            property_id, {"name": date(2026, 1, 1)}, actor="trial", occurred_at=STAMP
        )


def test_a_unit_update_refuses_a_non_positive_area(
    database: Database, audit: AuditTrail, property_id: int
) -> None:
    """Creation refuses an area of zero; the update path has to answer the same way."""
    units = UnitStore(database, audit)
    created = units.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=property_id,
        code="A-1",
        area_milli_sqm=100_000,
        market_rent_cents=100_000,
    )
    with pytest.raises(UnusableInput):
        units.update(created.id, {"area_milli_sqm": 0}, actor="trial", occurred_at=STAMP)


def test_a_unit_update_refuses_a_negative_market_rent(
    database: Database, audit: AuditTrail, property_id: int
) -> None:
    """A negative market rent reached the column check and came back as a database error."""
    units = UnitStore(database, audit)
    created = units.create(
        actor="trial",
        occurred_at=STAMP,
        property_id=property_id,
        code="A-1",
        area_milli_sqm=100_000,
        market_rent_cents=100_000,
    )
    with pytest.raises(UnusableInput):
        units.update(created.id, {"market_rent_cents": -1}, actor="trial", occurred_at=STAMP)


def test_a_property_update_refuses_a_month_that_is_not_a_month(
    properties: PropertyStore, property_id: int
) -> None:
    """The column check answered with a constraint name; the store now names the month."""
    with pytest.raises(UnusableInput):
        properties.update(
            property_id, {"fiscal_year_start_month": 13}, actor="trial", occurred_at=STAMP
        )


def test_a_property_update_still_takes_a_real_month(
    properties: PropertyStore, property_id: int
) -> None:
    """A month inside the year is the point of the field, so it still lands."""
    updated = properties.update(
        property_id, {"fiscal_year_start_month": 7}, actor="trial", occurred_at=STAMP
    )
    assert updated.fiscal_year_start_month == 7


def test_a_property_refuses_a_timezone_the_system_cannot_resolve(
    properties: PropertyStore,
) -> None:
    """Every dated report is grouped by this name, so a typo has to stop at the door."""
    with pytest.raises(UnusableInput):
        properties.create(
            actor="trial",
            occurred_at=STAMP,
            code="P9",
            name="Depot",
            street="1 Main",
            city="Cairo",
            country_code="EG",
            timezone="Cairo/Nowhere",
        )


def test_a_property_update_refuses_a_timezone_the_system_cannot_resolve(
    properties: PropertyStore, property_id: int
) -> None:
    """The update path takes the same names as creation."""
    with pytest.raises(UnusableInput):
        properties.update(
            property_id, {"timezone": "Mars/Olympus"}, actor="trial", occurred_at=STAMP
        )


def test_a_property_refuses_a_currency_that_is_not_three_letters(
    properties: PropertyStore,
) -> None:
    """Money columns carry no symbol, so the code is the only thing that says which currency."""
    with pytest.raises(UnusableInput):
        properties.create(
            actor="trial",
            occurred_at=STAMP,
            code="P9",
            name="Depot",
            street="1 Main",
            city="Cairo",
            country_code="EG",
            currency="dollars",
        )


def test_a_property_update_refuses_a_currency_that_is_not_three_letters(
    properties: PropertyStore, property_id: int
) -> None:
    """A currency of four letters reached every money report as its own currency."""
    with pytest.raises(UnusableInput):
        properties.update(property_id, {"currency": "EGPX"}, actor="trial", occurred_at=STAMP)


def test_a_property_refuses_a_country_code_that_is_not_two_letters(
    properties: PropertyStore,
) -> None:
    """The address and the tax report read this field as a two-letter code."""
    with pytest.raises(UnusableInput):
        properties.create(
            actor="trial",
            occurred_at=STAMP,
            code="P9",
            name="Depot",
            street="1 Main",
            city="Cairo",
            country_code="Egypt",
        )


def test_a_property_update_refuses_a_country_code_that_is_not_two_letters(
    properties: PropertyStore, property_id: int
) -> None:
    """The update path takes the same shape as creation."""
    with pytest.raises(UnusableInput):
        properties.update(property_id, {"country_code": "EGY"}, actor="trial", occurred_at=STAMP)


def test_a_party_refuses_an_email_that_is_not_an_address(
    database: Database, audit: AuditTrail
) -> None:
    """A statement goes to this address, so a name without a domain stops here."""
    parties = PartyStore(database, audit)
    with pytest.raises(UnusableInput):
        parties.create(
            actor="trial",
            occurred_at=STAMP,
            code="T9",
            legal_name="Acme Ltd",
            email="acme-at-example",
        )


def test_a_party_update_refuses_an_email_that_is_not_an_address(
    database: Database, audit: AuditTrail
) -> None:
    """The update path takes the same addresses as creation."""
    parties = PartyStore(database, audit)
    created = parties.create(actor="trial", occurred_at=STAMP, code="T9", legal_name="Acme Ltd")
    with pytest.raises(UnusableInput):
        parties.update(created.id, {"email": "acme@"}, actor="trial", occurred_at=STAMP)
