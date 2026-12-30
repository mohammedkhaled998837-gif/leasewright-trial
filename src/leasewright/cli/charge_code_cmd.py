"""Charge codes: the catalogue every invoice line points at."""

from __future__ import annotations

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.options import CODE_REQUIRED_OPTION, csv_option
from leasewright.cli.render import choose, key_values
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.io.exports import charge_codes_csv
from leasewright.models.enums import AllocationBasis, ChargeKind
from leasewright.models.portfolio import ChargeCode
from leasewright.store.charge_codes import ChargeCodeStore


def render_charge_code(record: ChargeCode) -> str:
    return key_values(
        [
            ("id", str(record.id)),
            ("code", record.code),
            ("name", record.name),
            ("kind", record.kind.value),
            ("taxable", "yes" if record.taxable else "no"),
            ("allocation", record.allocation_basis.value),
        ]
    )


@click.group()
def charge_code_group() -> None:
    """Manage charge codes."""


@charge_code_group.command("create")
@CODE_REQUIRED_OPTION
@click.option("--name", required=True)
@click.option("--kind", required=True, type=click.Choice([member.value for member in ChargeKind]))
@click.option(
    "--allocation-basis",
    default=AllocationBasis.AREA.value,
    show_default=True,
    type=click.Choice([member.value for member in AllocationBasis]),
)
@click.option("--taxable", is_flag=True, help="Apply the configured tax rate to this charge.")
@pass_app
def charge_code_create(
    app: AppContext, code: str, name: str, kind: str, allocation_basis: str, taxable: bool
) -> tuple[int, str]:
    """Create a charge code."""

    record = ChargeCodeStore(app.database, app.audit).create(
        **app.stamp_kwargs(),
        code=code,
        name=name,
        kind=kind,
        allocation_basis=allocation_basis,
        taxable=taxable,
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_charge_code(record))


@charge_code_group.command("update")
@CODE_REQUIRED_OPTION
@click.option("--name", default=None, help="The name the invoice line shows.")
@click.option(
    "--taxable/--exempt",
    "taxable",
    default=None,
    help="Whether lines billed from now on carry tax.",
)
@click.option(
    "--allocation",
    "allocation_basis",
    default=None,
    type=click.Choice([member.value for member in AllocationBasis]),
)
@pass_app
def charge_code_update(
    app: AppContext,
    code: str,
    name: str | None,
    taxable: bool | None,
    allocation_basis: str | None,
) -> tuple[int, str]:
    """Change what a code says without breaking the sheets written against its code."""
    record = ChargeCodeStore(app.database, app.audit).update(
        **app.stamp_kwargs(),
        code=code,
        name=name,
        taxable=taxable,
        allocation_basis=allocation_basis,
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, render_charge_code(record))


@charge_code_group.command("list")
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def charge_code_list(app: AppContext, csv_path: str | None) -> tuple[int, str]:
    """List charge codes."""

    records = ChargeCodeStore(app.database, app.audit).all()
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, charge_codes_csv(records), unit="charge codes")
    return answer_table(
        app,
        ["code", "name", "kind", "taxable"],
        [
            [record.code, record.name, record.kind.value, "yes" if record.taxable else "no"]
            for record in records
        ],
        payload=records,
        empty="no charge codes",
    )


GROUPS = (charge_code_group,)
