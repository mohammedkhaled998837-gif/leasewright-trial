"""Running leases with no rent step on them at all."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import escalation_missing_csv
from leasewright.service.escalation_missing import MissingStepService


@report_group.command("escalation-missing")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_escalation_missing(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which leases long enough for a step carry none."""
    day = app.day_of(as_of)
    service = MissingStepService(app.database, app.audit)
    rows, total = service.rows(as_of=day)
    if csv_path is not None:
        return write_sheet_answer(
            app, csv_path, escalation_missing_csv(rows, as_of=day), unit="leases"
        )
    body = table(
        ["lease", "property", "started", "rent", "steps"],
        [
            [
                row.lease_code,
                row.property_code,
                row.start_date.isoformat(),
                money_column(row.rent_cents),
                str(row.steps),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.missing} of {total.leases} leases carry no rent step, "
        f"{money_column(total.rent_cents)} a month billed at one figure",
    )
    payload = {
        "leases": [{**asdict(row), "missing": row.is_missing(day)} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease is running")
