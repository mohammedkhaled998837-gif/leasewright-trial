"""The total a bill states against the lines it carries."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import invoice_balance_csv
from leasewright.service.invoice_balance import InvoiceBalanceService


@report_group.command("invoice-balance")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_invoice_balance(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which bills do not add up from their own lines."""
    service = InvoiceBalanceService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, invoice_balance_csv(rows), unit="invoices")
    body = table(
        ["invoice", "lease", "period", "lines", "subtotal", "total", "gap"],
        [
            [
                row.number,
                row.lease_code,
                f"{row.period_start} to {row.period_end}",
                money_column(row.lines_cents),
                money_column(row.subtotal_cents),
                money_column(row.total_cents),
                money_column(row.lines_gap_cents + row.total_gap_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.unbalanced} of {total.invoices} bills do not add up, "
        f"{money_column(total.gap_cents)} between them",
    )
    payload = {
        "invoices": [
            {
                **asdict(row),
                "lines_gap_cents": row.lines_gap_cents,
                "total_gap_cents": row.total_gap_cents,
            }
            for row in rows
        ],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no invoice has been issued")
