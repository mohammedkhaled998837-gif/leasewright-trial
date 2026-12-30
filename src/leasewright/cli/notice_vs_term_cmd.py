"""The notice a lease asks for against the term it runs."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import notice_vs_term_csv
from leasewright.service.notice_vs_term import NoticeTermService


@report_group.command("notice-vs-term")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_notice_vs_term(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which leases ask for more notice than their own term allows."""
    service = NoticeTermService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, notice_vs_term_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "term days", "notice days", "impossible"],
        [
            [
                row.lease_code,
                row.property_code,
                str(row.term_days),
                str(row.notice_days),
                "yes" if row.is_impossible else "",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.impossible} of {total.leases} leases ask for notice longer than their term",
    )
    payload = {
        "leases": [
            {**asdict(row), "term_days": row.term_days, "is_impossible": row.is_impossible}
            for row in rows
        ],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease asks for notice")
