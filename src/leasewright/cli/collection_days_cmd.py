"""How long each month's money took to arrive.

Its own module rather than another command on `report_money_cmd`, which already carries the arrears
and the aging.
"""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import collection_days_band_csv, collection_days_csv
from leasewright.service.collection_days import CollectionDaysService, by_band

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("collection-days")
@click.option("--from", "from_date", required=True, type=DAY, help="First day of the window.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last day of the window.")
@PROPERTY_OPTION
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the months by how fast their cash settled instead of listing every month.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_collection_days(
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_band_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """How many days each month's cash took from the invoice it settled."""
    rows = CollectionDaysService(app.database, app.audit).rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    if by_band_flag:
        bands = by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, collection_days_band_csv(bands), unit="bands")
        body = table(
            ["band", "months", "settled"],
            [[item.band, str(item.months), money_column(item.settled_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "nothing settled in the window")
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, collection_days_csv(rows), unit="months")
    body = table(
        ["month", "settlements", "settled", "days on average", "worst"],
        [
            [
                row.month,
                str(row.settlements),
                f"{row.settled_cents / 100:.2f}",
                str(row.average_days),
                str(row.worst_days),
            ]
            for row in rows
        ],
    )
    if rows:
        settled = sum(row.settled_cents for row in rows)
        weighted = sum(row.average_days * row.settled_cents for row in rows)
        overall = 0 if settled <= 0 else round(weighted / settled)
        body = section(body, f"{overall} days on average over the window")
    return EXIT_ANSWERED, choose(
        app.json_mode, rows, body or "no payment was applied in this window"
    )


GROUPS = ()
