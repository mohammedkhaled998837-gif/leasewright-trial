"""Payments recorded without a reference."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import payment_no_reference_csv
from leasewright.service.payment_no_reference import PaymentNoReferenceService


@report_group.command("payment-no-reference")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_payment_no_reference(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which payments cannot be matched to a line on a statement."""
    service = PaymentNoReferenceService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, payment_no_reference_csv(rows), unit="payments")
    body = table(
        ["payment", "lease", "received", "method", "amount"],
        [
            [
                str(row.payment_id),
                row.lease_code,
                row.received_on.isoformat(),
                row.method,
                money_column(row.amount_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.payments} payments worth {money_column(total.amount_cents)} carry no reference",
    )
    payload = {"payments": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, answer or "every payment carries a reference"
    )
