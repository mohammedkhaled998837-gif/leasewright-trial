"""How fast the arrears are ageing, as one money-weighted number.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import arrears_velocity_csv
from leasewright.service.arrears_velocity import ArrearsVelocityService


@report_group.command("arrears-velocity")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_arrears_velocity(
    app: AppContext,
    as_of: datetime | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The arrears weighted by money, so one number says whether the book is ageing."""
    service = ArrearsVelocityService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of))
    total = service.total(rows)
    tenants = service.tenants(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, arrears_velocity_csv(tenants), unit="tenants")
    body = table(
        ["tenant", "invoices", "owed", "avg days late", "past 90 days"],
        [
            [
                item.tenant,
                str(item.invoices),
                money_column(item.outstanding_cents),
                str(item.average_days_late),
                f"{item.slow_bp / 100:.1f}%",
            ]
            for item in tenants
        ],
    )
    answer = section(
        body,
        f"the book is {total.average_days_late} days late on average, "
        f"{total.slow_bp / 100:.1f}% of it past 90 days",
    )
    payload = {"tenants": [asdict(item) for item in tenants], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "nothing is outstanding")


GROUPS = ()
