"""How many days after a period ends its invoice is raised.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import billing_lag_csv
from leasewright.service.billing_lag import BillingLagService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("billing-lag")
@click.option("--from", "start", required=True, type=DAY, help="First issue date to include.")
@click.option("--to", "end", required=True, type=DAY, help="Last issue date to include.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_billing_lag(
    app: AppContext,
    start: datetime,
    end: datetime,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The days between the end of a period and the day its invoice was issued."""
    service = BillingLagService(app.database, app.audit)
    rows, total = service.rows(start=start.date(), end=end.date(), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, billing_lag_csv(rows), unit="invoices")
    body = table(
        ["invoice", "property", "period ended", "issued", "days"],
        [
            [
                row.number,
                row.property_code,
                row.period_end.isoformat(),
                row.issued_on.isoformat(),
                str(row.days),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.invoices} invoices went out {total.average_days} days after their period, "
        f"the worst {total.worst_days}",
    )
    payload = {"invoices": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "nothing was issued")


GROUPS = ()
