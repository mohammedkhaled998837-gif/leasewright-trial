"""How much of the debt written off came back.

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
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import write_off_recovery_csv
from leasewright.service.write_off_recovery import WriteOffRecoveryService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("write-off-recovery")
@click.option("--from", "start", required=True, type=DAY, help="First day of the window.")
@click.option("--to", "end", required=True, type=DAY, help="Last day of the window.")
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_write_off_recovery(
    app: AppContext,
    start: datetime,
    end: datetime,
    csv_path: str | None,
) -> tuple[int, str]:
    """The debt given up on in the window and the share of it that came back."""
    service = WriteOffRecoveryService(app.database, app.audit)
    rows = service.rows(start=start.date(), end=end.date())
    total = service.total(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, write_off_recovery_csv(rows), unit="months")
    body = table(
        ["month", "written off", "recovered", "came back"],
        [
            [
                row.period,
                money_column(row.written_off_cents),
                money_column(row.recovered_cents),
                f"{row.recovery_bp / 100:.1f}%",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.recovery_bp / 100:.1f}% of what was written off in the window came back",
    )
    payload = {"months": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "nothing was written off")


GROUPS = ()
