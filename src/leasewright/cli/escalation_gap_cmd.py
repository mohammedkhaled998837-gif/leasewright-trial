"""Which running leases have no rent step ahead of them.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import escalation_gap_csv
from leasewright.service.escalation_gap import EscalationGapService


@report_group.command("escalation-gap")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_escalation_gap(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The running leases whose rent will not move again before they end."""
    service = EscalationGapService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, escalation_gap_csv(rows), unit="leases")
    body = table(
        ["lease", "tenant", "property", "unit", "rent", "ends"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.unit_code,
                money_column(row.rent_cents),
                "-" if row.ends_on is None else row.ends_on.isoformat(),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.flat_leases} of {total.leases} leases have no step ahead, "
        f"{total.flat_bp / 100:.1f}% of the rent",
    )
    payload = {"leases": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "every lease has a step ahead")


GROUPS = ()
