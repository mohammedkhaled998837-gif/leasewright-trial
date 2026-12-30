"""How long a tenant waits for the deposit after the tenancy ends.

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
from leasewright.io.exports import refund_lag_csv
from leasewright.service.refund_lag import RefundLagService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("refund-lag")
@click.option("--from", "start", required=True, type=DAY, help="First refund date to include.")
@click.option("--to", "end", required=True, type=DAY, help="Last refund date to include.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_refund_lag(
    app: AppContext,
    start: datetime,
    end: datetime,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The days between a tenancy ending and its deposit going back."""
    service = RefundLagService(app.database, app.audit)
    rows, total = service.rows(start=start.date(), end=end.date(), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, refund_lag_csv(rows), unit="refunds")
    body = table(
        ["lease", "tenant", "property", "ended", "refunded", "days", "amount"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.ended_on.isoformat(),
                row.refunded_on.isoformat(),
                str(row.days),
                money_column(row.amount_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.refunds} refunds went back {total.average_days} days after the tenancy ended, "
        f"the worst {total.worst_days}",
    )
    payload = {"refunds": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no refund was paid")


GROUPS = ()
