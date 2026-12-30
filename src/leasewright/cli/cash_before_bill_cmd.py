"""Money applied to a bill that had not been issued when it arrived."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import cash_before_bill_csv
from leasewright.service.cash_before_bill import CashBeforeBillService


@report_group.command("cash-before-bill")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_cash_before_bill(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which payments were matched to a bill dated after they arrived."""
    service = CashBeforeBillService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cash_before_bill_csv(rows), unit="applications")
    body = table(
        ["payment", "lease", "invoice", "received", "issued", "days early", "amount"],
        [
            [
                str(row.payment_id),
                row.lease_code,
                row.invoice_number,
                row.received_on.isoformat(),
                row.issue_date.isoformat(),
                str(row.days_early),
                money_column(row.amount_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.early} applications match {money_column(total.early_cents)} to a bill that did "
        "not exist yet",
    )
    payload = {
        "applications": [{**asdict(row), "days_early": row.days_early} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no cash is matched early")
