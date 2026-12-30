"""The status a unit carries against the leases that actually run on it."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import unit_occupancy_csv
from leasewright.service.unit_occupancy import UnitOccupancyService


@report_group.command("unit-occupancy")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_unit_occupancy(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which units disagree with the leases running on them."""
    service = UnitOccupancyService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, unit_occupancy_csv(rows), unit="units")
    body = table(
        ["unit", "property", "status", "running leases", "leases", "disagrees"],
        [
            [
                row.unit_code,
                row.property_code,
                row.unit_status,
                str(row.running_leases),
                row.lease_codes,
                row.explanation,
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.disagreeing} of {total.units} units disagree with their leases: "
        f"{total.marked_let} marked let with nobody in them, {total.marked_vacant} let and marked "
        "vacant",
    )
    payload = {
        "units": [{**asdict(row), "disagrees": row.disagrees} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no unit is on the books")
