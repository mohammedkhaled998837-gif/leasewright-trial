"""Portfolio records: properties, units, tenants and charge codes."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from leasewright.models.enums import AllocationBasis, ChargeKind, UnitStatus


@dataclass(frozen=True)
class Property:
    id: int
    code: str
    name: str
    street: str
    city: str
    region: str | None
    postal_code: str | None
    country_code: str
    currency: str
    timezone: str
    fiscal_year_start_month: int
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Property:
        return cls(
            id=row["id"],
            code=row["code"],
            name=row["name"],
            street=row["street"],
            city=row["city"],
            region=row["region"],
            postal_code=row["postal_code"],
            country_code=row["country_code"],
            currency=row["currency"],
            timezone=row["timezone"],
            fiscal_year_start_month=row["fiscal_year_start_month"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True)
class Unit:
    id: int
    property_id: int
    code: str
    name: str | None
    floor: str | None
    area_milli_sqm: int
    status: UnitStatus
    market_rent_cents: int
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Unit:
        return cls(
            id=row["id"],
            property_id=row["property_id"],
            code=row["code"],
            name=row["name"],
            floor=row["floor"],
            area_milli_sqm=row["area_milli_sqm"],
            status=UnitStatus(row["status"]),
            market_rent_cents=row["market_rent_cents"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @property
    def area_sqm(self) -> float:
        """Square metres for display only; arithmetic uses ``area_milli_sqm``."""
        return self.area_milli_sqm / 1000


@dataclass(frozen=True)
class Party:
    id: int
    code: str
    legal_name: str
    contact_name: str | None
    email: str | None
    phone: str | None
    tax_id: str | None
    billing_street: str | None
    billing_city: str | None
    billing_region: str | None
    billing_postal_code: str | None
    billing_country_code: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Party:
        return cls(
            id=row["id"],
            code=row["code"],
            legal_name=row["legal_name"],
            contact_name=row["contact_name"],
            email=row["email"],
            phone=row["phone"],
            tax_id=row["tax_id"],
            billing_street=row["billing_street"],
            billing_city=row["billing_city"],
            billing_region=row["billing_region"],
            billing_postal_code=row["billing_postal_code"],
            billing_country_code=row["billing_country_code"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True)
class ChargeCode:
    id: int
    code: str
    name: str
    kind: ChargeKind
    taxable: bool
    allocation_basis: AllocationBasis
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> ChargeCode:
        return cls(
            id=row["id"],
            code=row["code"],
            name=row["name"],
            kind=ChargeKind(row["kind"]),
            taxable=bool(row["taxable"]),
            allocation_basis=AllocationBasis(row["allocation_basis"]),
            created_at=row["created_at"],
        )


def utc_now() -> str:
    """The one timestamp format the tool writes, so string order is time order."""
    return datetime.now().astimezone().replace(microsecond=0).isoformat()
