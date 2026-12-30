"""The rent the agreed steps will add over the coming year.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import scheduled_growth_csv
from leasewright.service.scheduled_growth import ScheduledGrowthService


@report_group.command("scheduled-growth")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_scheduled_growth(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """What the agreed steps add to the roll's rent over the next twelve months."""
    service = ScheduledGrowthService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, scheduled_growth_csv(rows), unit="steps")
    body = table(
        ["takes effect", "lease", "tenant", "before", "after", "adds"],
        [
            [
                row.effective_date.isoformat(),
                row.lease_code,
                row.tenant,
                money_column(row.rent_before_cents),
                money_column(row.rent_after_cents),
                money_column(row.step_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.steps} steps add {money_column(total.step_cents)} a month, "
        f"{total.growth_bp / 100:.1f}% of the roll",
    )
    payload = {"steps": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no step is agreed ahead")


GROUPS = ()
