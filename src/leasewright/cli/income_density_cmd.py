"""What a square metre of let area bills for the window.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import income_density_csv
from leasewright.service.income_density import IncomeDensityService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("income-density")
@click.option("--from", "start", required=True, type=DAY, help="First period start.")
@click.option("--to", "end", required=True, type=DAY, help="Last period start.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_income_density(
    app: AppContext,
    start: datetime,
    end: datetime,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """Everything billed in the window against the area it was billed on."""
    service = IncomeDensityService(app.database, app.audit)
    rows = service.rows(start=start.date(), end=end.date(), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, income_density_csv(rows), unit="properties")
    body = table(
        ["property", "sqm let", "billed", "a sqm"],
        [
            [
                row.property_code,
                f"{row.area_milli_sqm / 1000:.1f}",
                money_column(row.billed_cents),
                money_column(row.per_sqm_cents),
            ]
            for row in rows
        ],
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, [asdict(row) for row in rows], body or "nothing was billed"
    )


GROUPS = ()
