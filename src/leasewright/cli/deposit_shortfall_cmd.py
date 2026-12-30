"""How many days of rent the deposit shortfall leaves uncovered.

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
from leasewright.io.exports import deposit_shortfall_csv
from leasewright.service.deposit_shortfall import DepositShortfallService


@report_group.command("deposit-shortfall")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposit_shortfall(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The deposit shortfall per lease, stated in the days of rent it leaves uncovered."""
    service = DepositShortfallService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposit_shortfall_csv(rows), unit="leases")
    body = table(
        ["lease", "tenant", "agreed", "held", "short", "days uncovered"],
        [
            [
                row.lease_code,
                row.tenant,
                money_column(row.agreed_cents),
                money_column(row.held_cents),
                money_column(row.shortfall_cents),
                str(row.days_uncovered),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"the roll is short {money_column(total.short_cents)}, {total.days_uncovered} days of rent",
    )
    payload = {"leases": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "every lease holds its deposit")


GROUPS = ()
