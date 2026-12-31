"""Units whose recorded status disagrees with the leases on them."""

from __future__ import annotations

from dataclasses import asdict

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import unit_status_drift_csv
from leasewright.service.unit_status_drift import UnitStatusDriftService


@report_group.command("unit-status-drift")
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_unit_status_drift(app: AppContext, csv_path: str | None) -> tuple[int, str]:
    """Which units say one thing and carry another."""
    service = UnitStatusDriftService(app.database, app.audit)
    rows, total = service.rows(today=app.today)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, unit_status_drift_csv(rows), unit="units")
    body = table(
        ["property", "unit", "unit status", "running lease", "what disagrees"],
        [
            [
                row.property_code,
                row.unit_code,
                row.unit_status,
                row.running_lease or "-",
                row.direction,
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.drifted} of {total.units} units disagree with their leases, "
        f"{total.claiming_occupied} of them claiming occupancy nobody holds",
    )
    payload = {
        "units": [dict(asdict(row), direction=row.direction) for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, answer or "every unit agrees with its leases"
    )
