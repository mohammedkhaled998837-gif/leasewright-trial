"""How much of the rent that reached its end was kept, weighed rather than counted.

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
from leasewright.io.exports import renewal_capture_csv
from leasewright.service.renewal_capture import RenewalCaptureService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("renewal-capture")
@click.option("--from", "start", required=True, type=DAY, help="First day a term may end on.")
@click.option("--to", "end", required=True, type=DAY, help="Last day a term may end on.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_renewal_capture(
    app: AppContext,
    start: datetime,
    end: datetime,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The rent that reached its end against the rent the renewals carried on."""
    service = RenewalCaptureService(app.database, app.audit)
    rows = service.rows(start=start.date(), end=end.date(), property_code=property_code)
    total = service.total(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, renewal_capture_csv(rows), unit="properties")
    body = table(
        ["property", "ended", "rent ending", "renewed", "rent kept", "capture"],
        [
            [
                row.property_code,
                str(row.expiring_leases),
                money_column(row.expiring_cents),
                str(row.renewed_leases),
                money_column(row.renewed_cents),
                f"{row.capture_bp / 100:.1f}%",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"the roll kept {total.capture_bp / 100:.1f}% of the rent that ended, "
        f"{money_column(total.lost_cents)} did not renew",
    )
    payload = {"properties": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no term ended in that window")


GROUPS = ()
