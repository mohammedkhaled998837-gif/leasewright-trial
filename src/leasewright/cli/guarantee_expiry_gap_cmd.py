"""The day a guarantee runs out against the day its lease runs out."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import guarantee_expiry_gap_csv
from leasewright.service.guarantee_expiry_gap import GuaranteeExpiryGapService


@report_group.command("guarantee-expiry-gap")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_guarantee_expiry_gap(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which guarantees stop covering the term before the term stops."""
    service = GuaranteeExpiryGapService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, guarantee_expiry_gap_csv(rows), unit="guarantees")
    body = table(
        ["lease", "property", "guarantor", "expires", "term ends", "days short"],
        [
            [
                row.lease_code,
                row.property_code,
                row.party,
                row.expires_on.isoformat(),
                row.lease_end.isoformat(),
                str(row.days_short),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.short} of {total.guarantees} guarantees stop before the term does, "
        f"{total.days_short} days uncovered",
    )
    payload = {
        "guarantees": [{**asdict(row), "days_short": row.days_short} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no guarantee carries an expiry")
