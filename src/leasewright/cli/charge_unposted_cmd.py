"""Live charges that never reached an invoice: money nobody billed."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import charge_unposted_csv
from leasewright.service.charge_unposted import UnpostedChargeService


@report_group.command("charge-unposted")
@AS_OF_OPTION
@click.option("--days", default=90, show_default=True, type=click.IntRange(1, 3650))
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_charge_unposted(
    app: AppContext,
    as_of: datetime | None,
    days: int,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """Which live recurring charges the invoices of the window never carried."""
    service = UnpostedChargeService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), days=days, property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, charge_unposted_csv(rows), unit="charges")
    body = table(
        ["lease", "property", "code", "frequency", "amount", "lines"],
        [
            [
                row.lease_code,
                row.property_code,
                row.charge_code,
                row.frequency,
                money_column(row.amount_cents),
                "none" if row.is_unposted else str(row.lines_in_window),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.unposted} of {total.charges} live charges never billed in {days} days, "
        f"{money_column(total.unposted_cents)} a period",
    )
    payload = {
        "charges": [{**asdict(row), "is_unposted": row.is_unposted} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no charge is live")
