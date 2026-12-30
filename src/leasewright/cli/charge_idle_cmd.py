"""The charge codes nothing bills: configuration that costs money by sitting unused."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import charge_idle_csv
from leasewright.service.charge_idle import ChargeIdleService


@report_group.command("charge-idle")
@AS_OF_OPTION
@click.option("--days", default=90, show_default=True, type=click.IntRange(1, 3650))
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_charge_idle(
    app: AppContext, as_of: datetime | None, days: int, csv_path: str | None
) -> tuple[int, str]:
    """Which charge codes billed nothing in the window, and which still carry a live charge."""
    service = ChargeIdleService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), days=days)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, charge_idle_csv(rows), unit="codes")
    body = table(
        ["code", "name", "kind", "live charges", "lines", "idle"],
        [
            [
                row.code,
                row.name,
                row.kind,
                str(row.live_charges),
                str(row.lines),
                "yes" if row.is_idle else "",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.idle} of {total.codes} charge codes billed nothing in the last {days} days",
    )
    payload = {
        "codes": [{**asdict(row), "is_idle": row.is_idle} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no charge code is configured")
