"""Every movement of tenant deposit money in a window, with the reason it gives.

Its own module rather than another command on `lease_deposit_cmd`, which records the movements
rather than reporting them.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    deposit_movement_tenant_csv,
    deposit_movements_by_month_csv,
    deposit_movements_by_property_csv,
    deposit_movements_csv,
)
from leasewright.service.deposit_movements import DepositMovementsService, by_month
from leasewright.service.deposit_movements import by_tenant as movements_by_tenant

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("deposit-movements")
@click.option("--from", "from_date", required=True, type=DAY, help="First day of the window.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last day of the window.")
@PROPERTY_OPTION
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the movements up per month instead of listing every movement.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the movements up per tenant instead of listing every movement.",
)
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the movements up per property instead of listing every movement.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposit_movements(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property_flag: bool,
    by_month_flag: bool,
    by_tenant_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What moved in the deposit ledger, with the reason each movement gives."""
    service = DepositMovementsService(app.database, app.audit)
    rows = service.rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    if by_tenant_flag:
        tenants = movements_by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, deposit_movement_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "movements", "in", "out"],
            [
                [
                    item.tenant,
                    str(item.movements),
                    money_column(item.in_cents),
                    money_column(item.out_cents),
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, tenants, body or "the ledger did not move")
    if by_month_flag:
        months = by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, deposit_movements_by_month_csv(months), unit="months"
            )
        body = table(
            ["month", "movements", "net"],
            [[item.month, str(item.movements), money_column(item.amount_cents)] for item in months],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, months, body or "no deposit moved in this window"
        )
    if by_property_flag:
        by_property_rows = service.by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app,
                csv_path,
                deposit_movements_by_property_csv(by_property_rows),
                unit="properties",
            )
        body = table(
            ["property", "movements", "net"],
            [
                [item.property_code, str(item.movements), money_column(item.amount_cents)]
                for item in by_property_rows
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, by_property_rows, body or "no deposit moved in this window"
        )
    totals = service.totals(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposit_movements_csv(rows), unit="movements")
    body = table(
        ["date", "movement", "lease", "tenant", "property", "amount", "reason"],
        [
            [
                row.occurred_on.isoformat(),
                row.kind,
                row.lease_code,
                row.tenant,
                row.property_code,
                money_column(row.amount_cents),
                row.reason or "-",
            ]
            for row in rows
        ],
    )
    if totals:
        closing = ", ".join(
            f"{total.kind} {total.movements} for {money_column(total.amount_cents)}"
            for total in totals
        )
        body = section(body, closing)
    payload = {"rows": [asdict(row) for row in rows], "totals": [asdict(t) for t in totals]}
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "no deposit moved in this window")


GROUPS = ()
