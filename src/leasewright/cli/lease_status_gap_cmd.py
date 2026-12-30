"""The status a lease carries against the dates it states."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import lease_status_gap_csv
from leasewright.service.lease_status_gap import LeaseStatusGapService


@report_group.command("lease-status-gap")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_lease_status_gap(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which leases carry a status their own dates contradict."""
    day = app.day_of(as_of)
    service = LeaseStatusGapService(app.database, app.audit)
    rows, total = service.rows(as_of=day)
    if csv_path is not None:
        return write_sheet_answer(
            app, csv_path, lease_status_gap_csv(rows, as_of=day), unit="leases"
        )
    body = table(
        ["lease", "property", "status", "term", "disagrees"],
        [
            [
                row.lease_code,
                row.property_code,
                row.status,
                f"{row.start_date} to {row.end_date or 'open'}",
                row.explanation(day),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.disagreeing} of {total.leases} leases carry a status their dates contradict",
    )
    payload = {
        "leases": [{**asdict(row), "disagrees": row.explanation(day)} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease is on the books")
