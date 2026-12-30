"""The rent still contracted under the leases on the roll.

Its own module rather than another command on `report_cmd`, which is already past the size where
the next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    lease_backlog_csv,
    lease_backlog_horizon_csv,
    lease_backlog_totals_csv,
)
from leasewright.service.lease_backlog import LeaseBacklogService
from leasewright.service.lease_backlog import by_horizon as backlog_by_horizon


@report_group.command("backlog")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option("--by-lease", is_flag=True, help="List the leases under the total.")
@click.option(
    "--by-expiry",
    "by_expiry_flag",
    is_flag=True,
    help="Split the contracted rent by how soon the leases run out.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_backlog(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    by_lease: bool,
    by_expiry_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """The rent the running leases still promise, in total and per property."""
    service = LeaseBacklogService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if by_expiry_flag:
        horizons = backlog_by_horizon(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, lease_backlog_horizon_csv(horizons), unit="horizons"
            )
        body = table(
            ["runs out", "leases", "rent", "backlog"],
            [
                [
                    item.horizon,
                    str(item.leases),
                    money_column(item.monthly_rent_cents),
                    money_column(item.backlog_cents),
                ]
                for item in horizons
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, horizons, body or "nothing is running")
    if by_lease:
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, lease_backlog_csv(rows), unit="leases")
        body = table(
            ["lease", "property", "ends", "months left", "rent", "backlog"],
            [
                [
                    row.lease_code,
                    row.property_code,
                    "open ended" if row.ends_on is None else row.ends_on.isoformat(),
                    str(row.months_left),
                    money_column(row.rent_cents),
                    money_column(row.backlog_cents),
                ]
                for row in rows
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, rows, body or "nothing is running")
    totals = service.totals(rows)
    if csv_path is not None:
        return write_sheet_answer(
            app, csv_path, lease_backlog_totals_csv(totals), unit="properties"
        )
    body = table(
        ["property", "leases", "months", "monthly rent", "backlog", "open ended"],
        [
            [
                total.property_code,
                str(total.leases),
                str(total.months_left),
                money_column(total.monthly_rent_cents),
                money_column(total.backlog_cents),
                str(total.open_ended),
            ]
            for total in totals
        ],
    )
    backlog = sum(total.backlog_cents for total in totals)
    answer = section(body, f"contracted backlog  {money_column(backlog)}")
    payload = {"totals": [asdict(total) for total in totals], "backlog_cents": backlog}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer)


GROUPS = ()
