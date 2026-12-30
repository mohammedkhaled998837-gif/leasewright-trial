"""The months a lease's term covers against the months its bills cover."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import billing_months_csv
from leasewright.service.billing_months import BillingMonthService


@report_group.command("billing-months")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_billing_months(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which months of a running term no invoice covers."""
    service = BillingMonthService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, billing_months_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "term", "billed months", "missing"],
        [
            [
                row.lease_code,
                row.property_code,
                f"{row.start_date} to {row.end_date or 'open'}",
                str(len(row.billed_months)),
                ", ".join(row.missing_months) or "-",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.gapped} of {total.leases} leases have months no bill covers, "
        f"{total.missing_months} months between them",
    )
    payload = {
        "leases": [
            {
                **asdict(row),
                "billed_months": list(row.billed_months),
                "missing_months": list(row.missing_months),
            }
            for row in rows
        ],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease is running")
