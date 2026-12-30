"""Row mapping for portfolio records, including enum parsing failures."""

from __future__ import annotations

import sqlite3
from typing import cast

import pytest

from leasewright.errors import UnusableInput
from leasewright.models.enums import AllocationBasis, ChargeKind, LeaseStatus, UnitStatus
from leasewright.models.portfolio import ChargeCode, Party, Property, Unit


class _Row(dict[str, object]):
    """Minimal stand-in for sqlite3.Row, which cannot be built in a test."""


def row(**values: object) -> sqlite3.Row:
    """Build a row-like mapping with every column the mappers read."""
    return cast("sqlite3.Row", _Row(values))


def property_row() -> sqlite3.Row:
    return cast(
        "sqlite3.Row",
        _Row(
            id=1,
            code="P1",
            name="Depot",
            street="1 Main",
            city="Springfield",
            region=None,
            postal_code="12345",
            country_code="US",
            currency="USD",
            timezone="UTC",
            fiscal_year_start_month=1,
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        ),
    )


def unit_row() -> sqlite3.Row:
    return cast(
        "sqlite3.Row",
        _Row(
            id=2,
            property_id=1,
            code="A-1",
            name="Front office",
            floor="G",
            area_milli_sqm=125_500,
            status="vacant",
            market_rent_cents=250_000,
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        ),
    )


def test_property_maps_every_column() -> None:
    mapped = Property.from_row(property_row())
    assert mapped.code == "P1"
    assert mapped.region is None
    assert mapped.fiscal_year_start_month == 1


def test_unit_maps_status_and_area() -> None:
    mapped = Unit.from_row(unit_row())
    assert mapped.status is UnitStatus.VACANT
    assert mapped.area_sqm == 125.5


def test_party_maps_optional_contact_fields() -> None:
    mapped = Party.from_row(
        cast(
            "sqlite3.Row",
            _Row(
                id=3,
                code="T1",
                legal_name="Acme Ltd",
                contact_name=None,
                email="ops@acme.test",
                phone=None,
                tax_id=None,
                billing_street=None,
                billing_city=None,
                billing_region=None,
                billing_postal_code=None,
                billing_country_code=None,
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
        )
    )
    assert mapped.legal_name == "Acme Ltd"
    assert mapped.contact_name is None


def test_charge_code_maps_taxable_flag_and_enums() -> None:
    mapped = ChargeCode.from_row(
        cast(
            "sqlite3.Row",
            _Row(
                id=4,
                code="RENT",
                name="Base rent",
                kind="rent",
                taxable=1,
                allocation_basis="area",
                created_at="2026-01-01T00:00:00+00:00",
            ),
        )
    )
    assert mapped.kind is ChargeKind.RENT
    assert mapped.taxable is True
    assert mapped.allocation_basis is AllocationBasis.AREA


def test_unknown_status_in_a_row_fails_loudly() -> None:
    broken = dict(unit_row())
    broken["status"] = "occupied-ish"
    with pytest.raises(ValueError):
        Unit.from_row(cast("sqlite3.Row", _Row(broken)))


def test_enum_parse_accepts_case_and_padding() -> None:
    assert LeaseStatus.parse(" Active ", field="status") is LeaseStatus.ACTIVE


def test_enum_parse_lists_the_allowed_values() -> None:
    with pytest.raises(UnusableInput) as caught:
        UnitStatus.parse("nope", field="status")
    assert "vacant" in caught.value.message
    assert caught.value.details["value"] == "nope"
