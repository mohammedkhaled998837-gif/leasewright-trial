"""Whether the options that were decided met their notice deadline.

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
from leasewright.io.exports import notice_compliance_csv
from leasewright.service.notice_compliance import NoticeComplianceService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("notice-compliance")
@click.option("--from", "start", required=True, type=DAY, help="First window end to include.")
@click.option("--to", "end", required=True, type=DAY, help="Last window end to include.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_notice_compliance(
    app: AppContext,
    start: datetime,
    end: datetime,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The decisions taken in the window against the deadline each had."""
    service = NoticeComplianceService(app.database, app.audit)
    rows = service.rows(start=start.date(), end=end.date(), property_code=property_code)
    total = service.total(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, notice_compliance_csv(rows), unit="decisions")
    body = table(
        ["decided", "deadline", "days late", "lease", "tenant", "rent"],
        [
            [
                row.decided_on.isoformat(),
                row.decide_by.isoformat(),
                str(row.days_late),
                row.lease_code,
                row.tenant,
                money_column(row.rent_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.decisions} decisions, {total.late} past the deadline, "
        f"{total.on_time_bp / 100:.1f}% met it",
    )
    payload = {"decisions": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no option was decided")


GROUPS = ()
