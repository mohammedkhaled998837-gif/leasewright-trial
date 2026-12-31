"""The invoice register: a window's billing added up by month.

Its own module rather than another command on `billing_cmd`, which is already past the size where
the next command belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import register_csv
from leasewright.service.register import RegisterService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("register")
@click.option("--from", "from_date", required=True, type=DAY, help="First period start.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last period start.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_register(
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """What the window billed, month by month, with the tax and what is still open."""
    service = RegisterService(app.database, app.audit)
    rows = service.register(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    totals = service.totals(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, register_csv(rows), unit="months")
    body = table(
        ["month", "invoices", "net", "tax", "total", "still open"],
        [
            [
                row.month,
                str(row.invoices),
                money_column(row.subtotal_cents),
                money_column(row.tax_cents),
                money_column(row.total_cents),
                money_column(row.outstanding_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{totals.invoices} invoice(s) for {money_column(totals.total_cents)}, "
        f"{money_column(totals.outstanding_cents)} still open",
    )
    payload = {
        "months": [
            {k: v for k, v in asdict(row).items() if k != "window_outstanding_cents"}
            for row in rows
        ],
        "totals": asdict(totals),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer)


GROUPS = ()
