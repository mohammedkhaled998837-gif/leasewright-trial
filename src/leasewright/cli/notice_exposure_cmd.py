"""What a missed notice deadline costs, priced by the rent the lease still promises.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import notice_exposure_csv
from leasewright.service.notice_exposure import NoticeExposureService


@report_group.command("notice-exposure")
@AS_OF_OPTION
@click.option("--within-days", default=90, show_default=True, type=click.IntRange(min=0))
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_notice_exposure(
    app: AppContext,
    as_of: datetime | None,
    within_days: int,
    csv_path: str | None,
) -> tuple[int, str]:
    """The open decisions in the horizon, each priced by the rent its lease still promises."""
    service = NoticeExposureService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), within_days=within_days)
    totals = service.totals(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, notice_exposure_csv(rows), unit="decisions")
    body = table(
        ["decide by", "days", "lease", "tenant", "kind", "at stake"],
        [
            [
                row.decide_by.isoformat(),
                str(row.days_left),
                row.lease_code,
                row.tenant,
                row.kind,
                money_column(row.at_stake_cents),
            ]
            for row in rows
        ],
    )
    ladder = table(
        ["horizon", "decisions", "at stake"],
        [[item.horizon, str(item.decisions), money_column(item.at_stake_cents)] for item in totals],
    )
    answer = section(body, ladder) if rows else "no decision falls inside that horizon"
    payload = {
        "decisions": [asdict(row) for row in rows],
        "horizons": [asdict(item) for item in totals],
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer)


GROUPS = ()
