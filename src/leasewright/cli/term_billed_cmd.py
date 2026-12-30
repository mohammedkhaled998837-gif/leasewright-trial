"""The term a lease states against the periods its bills cover."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import term_billed_csv
from leasewright.service.term_billed import TermBilledService


@report_group.command("term-billed")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_term_billed(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Where the bills stop before the term does, and where they run past it."""
    service = TermBilledService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, term_billed_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "term", "first bill", "last bill", "days unbilled"],
        [
            [
                row.lease_code,
                row.property_code,
                f"{row.start_date} to {row.end_date or 'open'}",
                "-" if row.first_billed is None else row.first_billed.isoformat(),
                "-" if row.last_billed is None else row.last_billed.isoformat(),
                str(row.days_unbilled),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.never_billed} leases were never billed, {total.past_the_term} are billed past "
        f"their term, and {total.days_unbilled} days of the rest are unbilled",
    )
    payload = {
        "leases": [
            {
                **asdict(row),
                "days_unbilled": row.days_unbilled,
                "is_billed_past_the_term": row.is_billed_past_the_term,
            }
            for row in rows
        ],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease is running")
