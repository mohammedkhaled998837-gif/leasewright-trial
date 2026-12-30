"""Deposits still held on leases that have ended."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import deposit_open_csv
from leasewright.service.deposit_open import OpenDepositService


@report_group.command("deposit-open")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposit_open(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which ended leases still hold a deposit, and how long it has waited."""
    day = app.day_of(as_of)
    service = OpenDepositService(app.database, app.audit)
    rows, total = service.rows(as_of=day)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposit_open_csv(rows, as_of=day), unit="leases")
    body = table(
        ["lease", "property", "tenant", "ended", "days waiting", "held"],
        [
            [
                row.lease_code,
                row.property_code,
                row.tenant,
                row.terminated_on.isoformat(),
                str(row.days_waiting(day)),
                money_column(row.held_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.open} of {total.leases} ended leases still hold {money_column(total.held_cents)}; "
        f"the oldest has waited {total.oldest_days} days",
    )
    payload = {
        "leases": [{**asdict(row), "days_waiting": row.days_waiting(day)} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no ended lease holds a deposit")
