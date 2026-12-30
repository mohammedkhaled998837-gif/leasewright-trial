"""Bills that were issued asking for nothing."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import invoice_zero_csv
from leasewright.service.invoice_zero import ZeroInvoiceService


@report_group.command("invoice-zero")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_invoice_zero(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which bills went out with a total of nothing."""
    service = ZeroInvoiceService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, invoice_zero_csv(rows), unit="invoices")
    body = table(
        ["invoice", "lease", "property", "period", "lines"],
        [
            [
                row.number,
                row.lease_code,
                row.property_code,
                f"{row.period_start} to {row.period_end}",
                str(row.lines),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.invoices} bills went out asking for nothing, {total.empty} of them with no line "
        "at all",
    )
    payload = {
        "invoices": [{**asdict(row), "is_empty": row.is_empty} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no bill asked for nothing")
