"""How long after a lease starts it is first billed.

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
from leasewright.io.exports import first_bill_csv
from leasewright.service.first_bill import FirstBillService


@report_group.command("first-bill")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_first_bill(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The days between a lease starting and the period its first invoice covers."""
    service = FirstBillService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, first_bill_csv(rows), unit="leases")
    body = table(
        ["lease", "tenant", "started", "first billed", "days", "rent"],
        [
            [
                row.lease_code,
                row.tenant,
                row.started_on.isoformat(),
                "-" if row.first_period is None else row.first_period.isoformat(),
                "unbilled" if row.is_unbilled else str(row.days),
                money_column(row.rent_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.unbilled} leases are unbilled, {money_column(total.unbilled_rent_cents)} a month; "
        f"the worst lag is {total.worst_days} days",
    )
    payload = {"leases": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease is running")


GROUPS = ()
