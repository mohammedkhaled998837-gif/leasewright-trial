"""How much of the fees charged were actually collected.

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
from leasewright.io.exports import fee_yield_csv
from leasewright.service.fee_yield import FeeYieldService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("fee-yield")
@click.option("--from", "start", required=True, type=DAY, help="First period start.")
@click.option("--to", "end", required=True, type=DAY, help="Last period start.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_fee_yield(
    app: AppContext,
    start: datetime,
    end: datetime,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The fees billed in the window and the share of them that came in."""
    service = FeeYieldService(app.database, app.audit)
    rows, total = service.rows(start=start.date(), end=end.date(), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, fee_yield_csv(rows), unit="properties")
    body = table(
        ["property", "invoices", "fees billed", "still owed", "collected"],
        [
            [
                row.property_code,
                str(row.invoices),
                money_column(row.billed_cents),
                money_column(row.outstanding_cents),
                f"{row.yield_bp / 100:.1f}%",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.yield_bp / 100:.1f}% of the fees billed came in, "
        f"{money_column(total.outstanding_cents)} is still owed",
    )
    payload = {"properties": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no fee was billed")


GROUPS = ()
