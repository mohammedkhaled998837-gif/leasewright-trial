"""Occupancy at each of the last month ends, which is the shape a single day cannot show.

Its own module rather than another command on `report_cmd`, which is already past the size where
the next report belongs somewhere else.
"""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import occupancy_trend_csv
from leasewright.service.occupancy_trend import OccupancyTrendService


@report_group.command("occupancy-trend")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--months",
    default=12,
    show_default=True,
    type=click.IntRange(min=1, max=60),
    help="How many month ends to state, ending with the month of --as-of.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_occupancy_trend(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    months: int,
    csv_path: str | None,
) -> tuple[int, str]:
    """How many units were let at each month end, and the share of units and of area."""
    rows = OccupancyTrendService(app.database, app.audit).months(
        as_of=app.day_of(as_of), months=months, property_code=property_code
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, occupancy_trend_csv(rows), unit="months")
    body = table(
        ["month", "units", "let", "let %", "area let %"],
        [
            [
                row.month,
                str(row.units),
                str(row.let_units),
                f"{row.unit_occupancy_bp / 100:.1f}",
                f"{row.area_occupancy_bp / 100:.1f}",
            ]
            for row in rows
        ],
    )
    if rows:
        first, last = rows[0], rows[-1]
        moved = (last.unit_occupancy_bp - first.unit_occupancy_bp) / 100
        body = section(
            body,
            f"{first.month} to {last.month}: {moved:+.1f} points of unit occupancy",
        )
    return EXIT_ANSWERED, choose(app.json_mode, rows, body or "no month to state")


GROUPS = ()
