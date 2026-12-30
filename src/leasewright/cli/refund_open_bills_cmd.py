"""Deposits returned while the lease still owed money."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import refund_open_bills_csv
from leasewright.service.refund_open_bills import RefundOpenBillsService


@report_group.command("refund-open-bills")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_refund_open_bills(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which deposits went back while the lease still owed money."""
    service = RefundOpenBillsService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, refund_open_bills_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "tenant", "refunded", "outstanding"],
        [
            [
                row.lease_code,
                row.property_code,
                row.tenant,
                money_column(row.refunded_cents),
                money_column(row.outstanding_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.open} of {total.leases} refunded leases still owe "
        f"{money_column(total.outstanding_cents)} after the deposit went back",
    )
    payload = {
        "leases": [{**asdict(row), "is_open": row.is_open} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no deposit has been refunded")
