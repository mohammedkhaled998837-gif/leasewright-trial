"""Drafts that were built and never issued."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import invoice_unissued_csv
from leasewright.service.invoice_unissued import UnissuedInvoiceService


@report_group.command("invoice-unissued")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_invoice_unissued(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which bills were prepared and never sent to the tenant."""
    day = app.day_of(as_of)
    service = UnissuedInvoiceService(app.database, app.audit)
    rows, total = service.rows(as_of=day)
    if csv_path is not None:
        return write_sheet_answer(
            app, csv_path, invoice_unissued_csv(rows, as_of=day), unit="invoices"
        )
    body = table(
        ["invoice", "lease", "property", "period", "days waiting", "total"],
        [
            [
                row.number,
                row.lease_code,
                row.property_code,
                f"{row.period_start} to {row.period_end}",
                str(row.days_waiting(day)),
                money_column(row.total_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.drafts} drafts are waiting on {money_column(total.total_cents)}; "
        f"the oldest has sat {total.oldest_days} days",
    )
    payload = {
        "invoices": [{**asdict(row), "days_waiting": row.days_waiting(day)} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no draft is waiting")
