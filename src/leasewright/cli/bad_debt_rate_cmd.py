"""What share of what was billed was written off, which is what a credit policy turns on.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import bad_debt_rate_csv
from leasewright.service.bad_debt_rate import BadDebtRateService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("bad-debt-rate")
@click.option("--from", "start", required=True, type=DAY, help="First period start.")
@click.option("--to", "end", required=True, type=DAY, help="Last period start.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_bad_debt_rate(
    app: AppContext,
    start: datetime,
    end: datetime,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The bad debt as a share of what was billed, per property and for the book."""
    service = BadDebtRateService(app.database, app.audit)
    rows = service.rows(start=start.date(), end=end.date(), property_code=property_code)
    total = service.total(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, bad_debt_rate_csv(rows), unit="properties")
    body = table(
        ["property", "billed", "written off", "recovered", "net loss", "rate"],
        [
            [
                row.property_code,
                money_column(row.billed_cents),
                money_column(row.written_off_cents),
                money_column(row.recovered_cents),
                money_column(row.net_loss_cents),
                f"{row.rate_bp / 100:.2f}%",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"the book gave up {total.rate_bp / 100:.2f}% of what it billed",
    )
    payload = {"properties": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "nothing was billed")


GROUPS = ()
