"""The turnover report: how much of the portfolio turned over, and what it cost in empty days.

Its own module rather than another command on `report_cmd`, which is already past the size where
the next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import turnover_band_csv, turnover_csv
from leasewright.service.turnover import TurnoverService
from leasewright.service.turnover import by_band as turnover_by_band

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("turnover")
@click.option("--from", "from_date", required=True, type=DAY, help="First day of the window.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last day of the window.")
@PROPERTY_OPTION
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the properties by how hard they churn instead of listing each one.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_turnover(
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_band_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Tenancies out, tenancies in, and the days each unit stood empty between them."""
    service = TurnoverService(app.database, app.audit)
    rows = service.rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    if by_band_flag:
        bands = turnover_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, turnover_band_csv(bands), unit="bands")
        body = table(
            ["band", "properties", "ended", "empty days"],
            [
                [item.band, str(item.properties), str(item.ended), str(item.gap_days)]
                for item in bands
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "nothing moved in the window")
    totals = service.totals(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, turnover_csv(rows), unit="properties")
    body = table(
        ["property", "units", "ended", "started", "turnover %", "gaps", "empty days", "avg gap"],
        [
            [
                row.property_code,
                str(row.units),
                str(row.ended),
                str(row.started),
                f"{row.turnover_bp / 100:.1f}",
                str(row.gaps),
                str(row.gap_days),
                str(row.average_gap_days),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"turnover {totals.turnover_bp / 100:.1f}% over {totals.gap_days} empty days",
    )
    payload = {"properties": [asdict(row) for row in rows], "totals": asdict(totals)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer)


GROUPS = ()
