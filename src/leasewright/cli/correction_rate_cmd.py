"""How often a bill has to be corrected, which is the quality of the billing.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import correction_rate_csv
from leasewright.service.correction_rate import CorrectionRateService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("correction-rate")
@click.option("--from", "start", required=True, type=DAY, help="First day of the window.")
@click.option("--to", "end", required=True, type=DAY, help="Last day of the window.")
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_correction_rate(
    app: AppContext,
    start: datetime,
    end: datetime,
    csv_path: str | None,
) -> tuple[int, str]:
    """The invoices issued in the window against the corrections made to them."""
    service = CorrectionRateService(app.database, app.audit)
    rate = service.build(start=start.date(), end=end.date())
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, correction_rate_csv([rate]), unit="rows")
    answer = (
        f"invoices issued   {rate.invoices}\n"
        f"corrections made  {rate.corrections}\n"
        f"one invoice in {max(1, rate.invoices // max(rate.corrections, 1))} was corrected"
    )
    return EXIT_ANSWERED, choose(app.json_mode, asdict(rate), answer)


GROUPS = ()
