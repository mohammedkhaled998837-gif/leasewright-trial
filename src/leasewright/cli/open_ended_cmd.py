"""Running leases with no end date."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import open_ended_csv
from leasewright.service.open_ended import OpenEndedService


@report_group.command("open-ended")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_open_ended(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which running leases never end on their own."""
    service = OpenEndedService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, open_ended_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "tenant", "started", "rent", "notice"],
        [
            [
                row.lease_code,
                row.property_code,
                row.tenant,
                row.start_date.isoformat(),
                money_column(row.rent_cents),
                str(row.notice_days),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.open_ended} leases run with no end date, {money_column(total.rent_cents)} a month "
        "the expiry reports never see",
    )
    payload = {"leases": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "every running lease has an end")
