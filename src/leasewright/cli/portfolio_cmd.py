"""Commands for properties, units, tenants and charge codes."""

from __future__ import annotations

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.options import CODE_REQUIRED_OPTION, LIMIT_OPTION, csv_option
from leasewright.cli.render import choose, key_values, money_column
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.io.exports import properties_csv, units_csv
from leasewright.models.enums import UnitStatus
from leasewright.models.portfolio import Party, Property, Unit
from leasewright.store.portfolio import PropertyStore
from leasewright.store.units import UnitStore

AREA_HINT = "Area in thousandths of a square metre: 125.5 sqm is 125500."


def render_property(record: Property) -> str:
    return key_values(
        [
            ("id", str(record.id)),
            ("code", record.code),
            ("name", record.name),
            ("address", f"{record.street}, {record.city} {record.postal_code or ''}".strip()),
            ("country", record.country_code),
            ("currency", record.currency),
            ("timezone", record.timezone),
            ("fiscal year starts", f"month {record.fiscal_year_start_month}"),
        ]
    )


def render_unit(record: Unit) -> str:
    return key_values(
        [
            ("id", str(record.id)),
            ("code", record.code),
            ("property", str(record.property_id)),
            ("area (sqm)", f"{record.area_sqm:.3f}"),
            ("status", record.status.value),
            ("market rent", money_column(record.market_rent_cents)),
        ]
    )


def render_party(record: Party) -> str:
    return key_values(
        [
            ("id", str(record.id)),
            ("code", record.code),
            ("legal name", record.legal_name),
            ("contact", record.contact_name or "-"),
            ("email", record.email or "-"),
            ("phone", record.phone or "-"),
        ]
    )


@click.group()
def property_group() -> None:
    """Manage properties."""


@property_group.command("create")
@click.option("--code", required=True, help="Short unique code, e.g. P1.")
@click.option("--name", required=True)
@click.option("--street", required=True)
@click.option("--city", required=True)
@click.option("--country-code", required=True, help="ISO 3166-1 alpha-2, e.g. US.")
@click.option("--region", default=None)
@click.option("--postal-code", default=None)
@click.option("--currency", default="USD", show_default=True)
@click.option("--timezone", default="UTC", show_default=True)
@click.option("--fiscal-year-start-month", default=1, show_default=True, type=click.IntRange(1, 12))
@pass_app
def property_create(
    app: AppContext,
    code: str,
    name: str,
    street: str,
    city: str,
    country_code: str,
    region: str | None,
    postal_code: str | None,
    currency: str,
    timezone: str,
    fiscal_year_start_month: int,
) -> tuple[int, str]:
    """Create a property."""

    record = PropertyStore(app.database, app.audit).create(
        **app.stamp_kwargs(),
        code=code,
        name=name,
        street=street,
        city=city,
        country_code=country_code,
        region=region,
        postal_code=postal_code,
        currency=currency,
        timezone=timezone,
        fiscal_year_start_month=fiscal_year_start_month,
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_property(record))


@property_group.command("list")
@LIMIT_OPTION
@click.option("--offset", default=0, show_default=True, type=click.IntRange(min=0))
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def property_list(
    app: AppContext, limit: int, offset: int, csv_path: str | None
) -> tuple[int, str]:
    """List properties."""

    records = PropertyStore(app.database, app.audit).all(limit=limit, offset=offset)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, properties_csv(records), unit="properties")
    return answer_table(
        app,
        ["code", "name", "city", "country"],
        [[record.code, record.name, record.city, record.country_code] for record in records],
        payload=records,
        empty="no properties",
    )


@property_group.command("show")
@click.argument("code")
@pass_app
def property_show(app: AppContext, code: str) -> tuple[int, str]:
    """Show one property by code."""

    record = PropertyStore(app.database, app.audit).by_code(code)
    return EXIT_ANSWERED, choose(app.json_mode, record, render_property(record))


@property_group.command("update")
@click.argument("property_id", type=int)
@click.option("--name", default=None)
@click.option("--street", default=None)
@click.option("--city", default=None)
@click.option("--region", default=None)
@click.option("--postal-code", default=None)
@pass_app
def property_update(
    app: AppContext,
    property_id: int,
    name: str | None,
    street: str | None,
    city: str | None,
    region: str | None,
    postal_code: str | None,
) -> tuple[int, str]:
    """Update the fields you pass; untouched fields keep their value."""

    changes = {
        key: value
        for key, value in {
            "name": name,
            "street": street,
            "city": city,
            "region": region,
            "postal_code": postal_code,
        }.items()
        if value is not None
    }
    record = PropertyStore(app.database, app.audit).update(
        property_id, changes, actor=app.require_actor(), occurred_at=app.stamp()
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_property(record))


@click.group()
def unit_group() -> None:
    """Manage units."""


@unit_group.command("create")
@click.option("--property", "property_code", required=True, help="Property code.")
@CODE_REQUIRED_OPTION
@click.option("--area-milli-sqm", required=True, type=int, help=AREA_HINT)
@click.option("--market-rent-cents", required=True, type=int)
@click.option("--name", default=None)
@click.option("--floor", default=None)
@click.option("--status", default=UnitStatus.VACANT.value, show_default=True)
@pass_app
def unit_create(
    app: AppContext,
    property_code: str,
    code: str,
    area_milli_sqm: int,
    market_rent_cents: int,
    name: str | None,
    floor: str | None,
    status: str,
) -> tuple[int, str]:
    """Create a unit inside a property."""

    owner = PropertyStore(app.database, app.audit).by_code(property_code)
    record = UnitStore(app.database, app.audit).create(
        **app.stamp_kwargs(),
        property_id=owner.id,
        code=code,
        area_milli_sqm=area_milli_sqm,
        market_rent_cents=market_rent_cents,
        name=name,
        floor=floor,
        status=status,
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_unit(record))


@unit_group.command("list")
@click.option("--property", "property_code", default=None)
@click.option("--status", "status_filter", default=None)
@LIMIT_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def unit_list(
    app: AppContext,
    property_code: str | None,
    status_filter: str | None,
    limit: int,
    csv_path: str | None,
) -> tuple[int, str]:
    """List units, optionally filtered."""

    store = UnitStore(app.database, app.audit)
    property_id = None
    if property_code is not None:
        property_id = PropertyStore(app.database, app.audit).by_code(property_code).id
    status = UnitStatus.parse(status_filter, field="status") if status_filter else None
    records = store.all(property_id=property_id, status=status, limit=limit)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, units_csv(records), unit="units")
    return answer_table(
        app,
        ["code", "area sqm", "status", "market rent"],
        [
            [
                record.code,
                f"{record.area_sqm:.3f}",
                record.status.value,
                money_column(record.market_rent_cents),
            ]
            for record in records
        ],
        payload=records,
        empty="no units",
    )


@unit_group.command("update")
@click.argument("unit_id", type=int)
@click.option("--status", default=None)
@click.option("--market-rent-cents", default=None, type=int)
@click.option("--name", default=None)
@pass_app
def unit_update(
    app: AppContext,
    unit_id: int,
    status: str | None,
    market_rent_cents: int | None,
    name: str | None,
) -> tuple[int, str]:
    """Update a unit's status, market rent or name."""

    changes = {
        key: value
        for key, value in {
            "status": status,
            "market_rent_cents": market_rent_cents,
            "name": name,
        }.items()
        if value is not None
    }
    record = UnitStore(app.database, app.audit).update(
        unit_id, changes, actor=app.require_actor(), occurred_at=app.stamp()
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_unit(record))


@click.group()
def party_group() -> None:
    """Manage tenants."""


GROUPS = (
    property_group,
    unit_group,
    party_group,
)
