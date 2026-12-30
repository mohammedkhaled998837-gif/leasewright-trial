"""Running leases with no deposit on the file and nothing held."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import no_security_csv
from leasewright.service.no_security import NoSecurityService


@report_group.command("no-security")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_no_security(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which running leases have neither a deposit term nor money held."""
    service = NoSecurityService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, no_security_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "tenant", "started", "stated", "held"],
        [
            [
                row.lease_code,
                row.property_code,
                row.tenant,
                row.start_date.isoformat(),
                money_column(row.stated_cents),
                money_column(row.held_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.unsecured} of {total.leases} running leases carry no security at all",
    )
    payload = {
        "leases": [{**asdict(row), "has_security": row.has_security} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease is running")
