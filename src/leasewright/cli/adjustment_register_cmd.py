"""Every credit, write-off and reversal in a window, with the reason each one gives.

Its own module rather than another command on `invoice_adjust_cmd`, which writes the adjustments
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
    adjustment_month_csv,
    adjustment_register_csv,
    adjustment_tenant_csv,
)
from leasewright.service.adjustment_register import AdjustmentRegisterService
from leasewright.service.adjustment_register import by_month as adjustments_by_month
from leasewright.service.adjustment_register import by_tenant as adjustments_by_tenant

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("adjustments")
@click.option("--from", "from_date", required=True, type=DAY, help="First day of the window.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last day of the window.")
@PROPERTY_OPTION
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the adjustments up per month instead of listing every one.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the adjustments up per tenant instead of listing every one.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_adjustments(
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_tenant_flag: bool,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What was credited or written off in the window, and why."""
    service = AdjustmentRegisterService(app.database, app.audit)
    rows = service.rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    if by_month_flag:
        months = adjustments_by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, adjustment_month_csv(months), unit="months")
        body = table(
            ["month", "adjustments", "amount"],
            [
                [item.period, str(item.adjustments), money_column(item.amount_cents)]
                for item in months
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, months, body or "nothing was adjusted in this window"
        )
    if by_tenant_flag:
        tenants = adjustments_by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, adjustment_tenant_csv(tenants), unit="tenants")
        body = table(
            ["tenant", "adjustments", "amount"],
            [
                [item.tenant, str(item.adjustments), money_column(item.amount_cents)]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, tenants, body or "nothing was adjusted in this window"
        )
    totals = service.totals(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, adjustment_register_csv(rows), unit="adjustments")
    body = table(
        ["at", "kind", "invoice", "lease", "tenant", "amount", "reason"],
        [
            [
                row.at[:10],
                row.kind,
                row.number,
                row.lease_code,
                row.tenant,
                money_column(row.amount_cents),
                row.reason,
            ]
            for row in rows
        ],
    )
    if totals:
        closing = ", ".join(
            f"{total.kind} {total.count} for {money_column(total.amount_cents)}" for total in totals
        )
        body = section(body, closing)
    payload = {"rows": [asdict(row) for row in rows], "totals": [asdict(t) for t in totals]}
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, body or "nothing was adjusted in this window"
    )


GROUPS = ()
