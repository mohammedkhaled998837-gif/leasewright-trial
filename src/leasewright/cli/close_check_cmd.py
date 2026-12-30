"""The month close check: what to look at before a month is closed.

Its own module rather than another command on `period_cmd`, which owns closing and reopening and
should not grow the read-only check beside them.
"""

from __future__ import annotations

from dataclasses import asdict

import click

from leasewright.calendar_math import Period, month_period
from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import close_check_csv
from leasewright.service.close_check import CloseCheckService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("close-check")
@click.option("--month", "month", required=True, help="The month to check, as YYYY-MM.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_close_check(
    app: AppContext, month: str, property_code: str | None, csv_path: str | None
) -> tuple[int, str]:
    """What to look at before closing a month, with a verdict on each line."""
    period = _month(month)
    service = CloseCheckService(app.database, app.audit)
    rows = service.checks(
        period_start=period.start, period_end=period.end, property_code=property_code
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, close_check_csv(rows), unit="checks")
    body = table(
        ["check", "state", "found"],
        [[row.check, row.state, row.detail] for row in rows],
    )
    answer = section(body, service.verdict(rows))
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {"checks": [asdict(row) for row in rows], "verdict": service.verdict(rows)},
        answer,
    )


def _month(value: str) -> Period:
    """The month a person typed, refused with the shape it should have."""
    try:
        year_text, month_text = value.split("-", 1)
        return month_period(int(year_text), int(month_text))
    except (ValueError, TypeError) as error:
        raise click.BadParameter("a month is written YYYY-MM") from error


GROUPS = ()
