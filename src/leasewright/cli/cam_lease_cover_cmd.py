"""CAM allocations to leases that ended in the year they were spread for."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import cam_lease_cover_csv
from leasewright.service.cam_lease_cover import CamLeaseCoverService


@report_group.command("cam-lease-cover")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_cam_lease_cover(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which pool shares sit on a lease that had already ended."""
    service = CamLeaseCoverService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cam_lease_cover_csv(rows), unit="allocations")
    body = table(
        ["pool", "year", "lease", "ended", "amount"],
        [
            [
                row.name,
                str(row.fiscal_year),
                row.lease_code,
                row.ended_on.isoformat(),
                money_column(row.amount_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.allocations} allocations worth {money_column(total.amount_cents)} sit on leases "
        "that ended before the pool year did",
    )
    payload = {"allocations": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, answer or "no share sits on an ended lease"
    )
