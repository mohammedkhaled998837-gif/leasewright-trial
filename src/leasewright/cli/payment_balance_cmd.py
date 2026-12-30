"""The money a payment states against the money it accounts for."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import payment_balance_csv
from leasewright.service.payment_balance import PaymentBalanceService


@report_group.command("payment-balance")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_payment_balance(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which payments do not account for the money they state."""
    service = PaymentBalanceService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, payment_balance_csv(rows), unit="payments")
    body = table(
        ["payment", "lease", "received", "amount", "applied", "unapplied", "gap"],
        [
            [
                str(row.payment_id),
                row.lease_code,
                row.received_on.isoformat(),
                money_column(row.amount_cents),
                money_column(row.applied_cents),
                money_column(row.unapplied_cents),
                money_column(row.gap_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.unbalanced} of {total.payments} payments do not account for themselves, "
        f"{money_column(total.gap_cents)} between them",
    )
    payload = {
        "payments": [{**asdict(row), "gap_cents": row.gap_cents} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no payment has been recorded")
