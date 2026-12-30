"""The deposit the lease promises against the deposit the ledger holds."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import deposit_hold_gap_csv
from leasewright.service.deposit_hold_gap import DepositHoldGapService


@report_group.command("deposit-hold-gap")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposit_hold_gap(
    app: AppContext, as_of: datetime | None, property_code: str | None, csv_path: str | None
) -> tuple[int, str]:
    """What each lease asks as security against what the ledger has actually taken."""
    service = DepositHoldGapService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposit_hold_gap_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "tenant", "stated", "held", "gap"],
        [
            [
                row.lease_code,
                row.property_code,
                row.tenant,
                money_column(row.stated_cents),
                money_column(row.held_cents),
                money_column(row.gap_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.short} of {total.leases} leases are short by {money_column(total.short_cents)}; "
        f"{money_column(total.over_cents)} is held over what the file says",
    )
    payload = {
        "leases": [{**asdict(row), "gap_cents": row.gap_cents} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease carries a deposit")
