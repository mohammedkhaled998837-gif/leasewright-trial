"""Units nobody holds, and how long they have been empty."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import vacant_since_csv
from leasewright.service.vacant_since import VacantSinceService


@report_group.command("vacant-since")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_vacant_since(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which units stand empty, and for how many days."""
    service = VacantSinceService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, vacant_since_csv(rows), unit="units")
    body = table(
        ["property", "unit", "area", "last let", "days vacant", "last rent"],
        [
            [
                row.property_code,
                row.unit_code,
                str(row.area_milli_sqm),
                row.last_end.isoformat() if row.last_end else "never let",
                str(row.days_vacant) if row.days_vacant is not None else "-",
                money_column(row.last_rent_cents or 0),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.vacant} of {total.units} units stand empty, oldest {total.oldest_days} days, "
        f"and the rent they last carried is {money_column(total.rent_cents)} a month",
    )
    payload = {"units": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "every unit is let")
