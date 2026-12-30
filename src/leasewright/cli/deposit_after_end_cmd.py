"""Deposit movements dated after the lease ended that are not a settlement."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import deposit_after_end_csv
from leasewright.service.deposit_after_end import DepositAfterEndService


@report_group.command("deposit-after-end")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposit_after_end(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which deposit movements landed on a lease that had already ended."""
    service = DepositAfterEndService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposit_after_end_csv(rows), unit="movements")
    body = table(
        ["lease", "property", "ended", "kind", "occurred", "amount"],
        [
            [
                row.lease_code,
                row.property_code,
                row.terminated_on.isoformat(),
                row.kind,
                row.occurred_on.isoformat(),
                money_column(row.amount_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.movements} movements worth {money_column(total.amount_cents)} landed on a lease "
        "that had already ended",
    )
    payload = {"movements": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no movement follows an end")
