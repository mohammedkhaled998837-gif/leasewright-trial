"""Stores for properties, units, tenants and charge codes."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from leasewright.errors import UnusableInput
from leasewright.models.portfolio import Party, Property
from leasewright.store.base import (
    apply_updates,
    as_int,
    as_optional_text,
    as_text,
    paginate,
    require_row,
)
from leasewright.wiring import AuditedComponent

CURRENCY_CODE_LENGTH = 3
COUNTRY_CODE_LENGTH = 2

FIRST_MONTH = 1
LAST_MONTH = 12

PROPERTY_COLUMNS = (
    "id",
    "code",
    "name",
    "street",
    "city",
    "region",
    "postal_code",
    "country_code",
    "currency",
    "timezone",
    "fiscal_year_start_month",
    "created_at",
    "updated_at",
)


def check_timezone(value: str) -> str:
    """A zone name the system can resolve, because every dated report is grouped by it."""
    name = as_text(value)
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as refused:
        raise UnusableInput(
            f"{name!r} is not a timezone the system knows; use a name like Africa/Cairo",
            field="timezone",
        ) from refused
    return name


def check_email(value: str) -> str:
    """One address, because a party's email is where a statement is sent."""
    address = as_text(value)
    local, _, domain = address.partition("@")
    if not local or not domain or "@" in domain or "." not in domain or " " in address:
        raise UnusableInput(
            f"{address!r} is not an email address; a statement cannot be sent to it",
            field="email",
        )
    return address


def check_currency(value: str) -> str:
    """A three-letter currency code, because money columns carry no symbol to say which."""
    code = as_text(value).upper()
    if len(code) != CURRENCY_CODE_LENGTH or not code.isalpha():
        raise UnusableInput(
            f"{code!r} is not a currency code; use three letters such as USD", field="currency"
        )
    return code


def check_country_code(value: str) -> str:
    """A two-letter country code, the shape the address and the tax reports read."""
    code = as_text(value).upper()
    if len(code) != COUNTRY_CODE_LENGTH or not code.isalpha():
        raise UnusableInput(
            f"{code!r} is not a country code; use two letters such as EG", field="country_code"
        )
    return code


class PropertyStore(AuditedComponent):
    def create(
        self,
        *,
        actor: str,
        occurred_at: str,
        code: str,
        name: str,
        street: str,
        city: str,
        country_code: str,
        region: str | None = None,
        postal_code: str | None = None,
        currency: str = "USD",
        timezone: str = "UTC",
        fiscal_year_start_month: int = 1,
    ) -> Property:
        with self._database.transaction():
            property_id = self.insert_audited(
                table="properties",
                values={
                    "code": as_text(code),
                    "name": as_text(name),
                    "street": as_text(street),
                    "city": as_text(city),
                    "region": as_optional_text(region),
                    "postal_code": as_optional_text(postal_code),
                    "country_code": check_country_code(country_code),
                    "currency": check_currency(currency),
                    "timezone": check_timezone(timezone),
                    "fiscal_year_start_month": as_int(fiscal_year_start_month),
                    "created_at": occurred_at,
                    "updated_at": occurred_at,
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="property",
                action="property.create",
                details={"code": code, "name": name},
            )
        return self.get(property_id)

    def get(self, property_id: int) -> Property:
        row = self._database.query_one(  # the column list is a module constant
            f"SELECT {', '.join(PROPERTY_COLUMNS)} FROM properties WHERE id = ?",  # noqa: S608
            (property_id,),
        )
        return Property.from_row(require_row(row, "property", property_id))

    def by_code(self, code: str) -> Property:
        row = self._database.query_one(  # the column list is a module constant
            f"SELECT {', '.join(PROPERTY_COLUMNS)} FROM properties WHERE code = ?",  # noqa: S608
            (code,),
        )
        return Property.from_row(require_row(row, "property", code))

    def update(
        self, property_id: int, changes: Mapping[str, Any], *, actor: str, occurred_at: str
    ) -> Property:
        coercers = {
            "code": as_text,
            "name": as_text,
            "street": as_text,
            "city": as_text,
            "region": as_optional_text,
            "postal_code": as_optional_text,
            "country_code": as_text,
            "currency": as_text,
            "timezone": as_text,
            "fiscal_year_start_month": as_int,
        }
        with self._database.transaction():
            record = self.get(property_id)
            if "email" in changes and changes["email"] is not None:
                changes = {**changes, "email": check_email(str(changes["email"]))}
            if "timezone" in changes:
                changes = {**changes, "timezone": check_timezone(str(changes["timezone"]))}
            if "currency" in changes:
                changes = {**changes, "currency": check_currency(str(changes["currency"]))}
            if "country_code" in changes:
                changes = {
                    **changes,
                    "country_code": check_country_code(str(changes["country_code"])),
                }
            if "fiscal_year_start_month" in changes:
                month = as_int(changes["fiscal_year_start_month"])
                if not FIRST_MONTH <= month <= LAST_MONTH:
                    # The column carries a check between 1 and 12, so an update used to come back
                    # as a database error naming the constraint instead of the month.
                    raise UnusableInput(
                        f"a fiscal year starts in a month between 1 and 12, not {month}",
                        property_code=record.code,
                        field="fiscal_year_start_month",
                    )
            apply_updates(
                self._database,
                table="properties",
                entity="property",
                entity_id=property_id,
                changes=changes,
                coercers=coercers,
                stamp=occurred_at,
            )
            self._audit.record(
                actor=actor,
                action="property.update",
                entity="property",
                entity_id=property_id,
                occurred_at=occurred_at,
                details={"fields": sorted(changes)},
            )
        return self.get(property_id)

    def all(self, *, limit: int = 100, offset: int = 0) -> list[Property]:
        limit, offset = paginate(limit, offset)
        rows = self._database.query(  # the column list is a module constant
            "SELECT "  # noqa: S608 - the column list is a module constant
            f"{', '.join(PROPERTY_COLUMNS)} FROM properties ORDER BY code LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return [Property.from_row(row) for row in rows]

    def count(self) -> int:
        return int(self._database.scalar("SELECT count(*) FROM properties") or 0)


class PartyStore(AuditedComponent):
    def create(
        self,
        *,
        actor: str,
        occurred_at: str,
        code: str,
        legal_name: str,
        contact_name: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        tax_id: str | None = None,
        billing_street: str | None = None,
        billing_city: str | None = None,
        billing_region: str | None = None,
        billing_postal_code: str | None = None,
        billing_country_code: str | None = None,
    ) -> Party:
        with self._database.transaction():
            party_id = self.insert_audited(
                table="parties",
                values={
                    "code": as_text(code),
                    "legal_name": as_text(legal_name),
                    "contact_name": as_optional_text(contact_name),
                    "email": None if email is None else check_email(email),
                    "phone": as_optional_text(phone),
                    "tax_id": as_optional_text(tax_id),
                    "billing_street": as_optional_text(billing_street),
                    "billing_city": as_optional_text(billing_city),
                    "billing_region": as_optional_text(billing_region),
                    "billing_postal_code": as_optional_text(billing_postal_code),
                    "billing_country_code": as_optional_text(billing_country_code),
                    "created_at": occurred_at,
                    "updated_at": occurred_at,
                },
                actor=actor,
                occurred_at=occurred_at,
                entity="party",
                action="party.create",
                details={"code": code, "legal_name": legal_name},
            )
        return self.get(party_id)

    def get(self, party_id: int) -> Party:
        row = self._database.query_one("SELECT * FROM parties WHERE id = ?", (party_id,))
        return Party.from_row(require_row(row, "party", party_id))

    def by_code(self, code: str) -> Party:
        row = self._database.query_one("SELECT * FROM parties WHERE code = ?", (code,))
        return Party.from_row(require_row(row, "party", code))

    def update(
        self, party_id: int, changes: Mapping[str, Any], *, actor: str, occurred_at: str
    ) -> Party:
        coercers = {
            "code": as_text,
            "legal_name": as_text,
            "contact_name": as_optional_text,
            "email": as_optional_text,
            "phone": as_optional_text,
            "tax_id": as_optional_text,
            "billing_street": as_optional_text,
            "billing_city": as_optional_text,
            "billing_region": as_optional_text,
            "billing_postal_code": as_optional_text,
            "billing_country_code": as_optional_text,
        }
        with self._database.transaction():
            self.get(party_id)
            if "email" in changes and changes["email"] is not None:
                changes = {**changes, "email": check_email(str(changes["email"]))}
            apply_updates(
                self._database,
                table="parties",
                entity="party",
                entity_id=party_id,
                changes=changes,
                coercers=coercers,
                stamp=occurred_at,
            )
            self._audit.record(
                actor=actor,
                action="party.update",
                entity="party",
                entity_id=party_id,
                occurred_at=occurred_at,
                details={"fields": sorted(changes)},
            )
        return self.get(party_id)

    def all(self, *, limit: int = 100, offset: int = 0) -> list[Party]:
        limit, offset = paginate(limit, offset)
        rows = self._database.query(
            "SELECT * FROM parties ORDER BY legal_name LIMIT ? OFFSET ?", (limit, offset)
        )
        return [Party.from_row(row) for row in rows]
