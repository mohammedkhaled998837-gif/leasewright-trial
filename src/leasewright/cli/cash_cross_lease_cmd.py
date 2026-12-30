"""Cash from one tenant applied to another tenant's bill."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import cash_cross_lease_csv
from leasewright.service.cash_cross_lease import CashCrossLeaseService


@report_group.command("cash-cross-lease")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_cash_cross_lease(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which payments settled a bill that belongs to another lease."""
    service = CashCrossLeaseService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cash_cross_lease_csv(rows), unit="applications")
    body = table(
        ["payment", "paid on", "billed to", "invoice", "received", "amount"],
        [
            [
                str(row.payment_id),
                row.paid_on_lease,
                row.billed_lease,
                row.invoice_number,
                row.received_on.isoformat(),
                money_column(row.amount_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.applications} applications move {money_column(total.amount_cents)} across a lease "
        "boundary",
    )
    payload = {"applications": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no cash crosses a lease")
