"""Invoices whose corrections are large against what they billed."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import adjust_heavy_csv
from leasewright.service.adjust_heavy import AdjustHeavyService


@report_group.command("adjust-heavy")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_adjust_heavy(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which bills were corrected by more than a fifth of what they billed."""
    service = AdjustHeavyService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, adjust_heavy_csv(rows), unit="invoices")
    body = table(
        ["invoice", "lease", "period", "billed", "corrections", "share bp"],
        [
            [
                row.number,
                row.lease_code,
                row.period_start.isoformat(),
                money_column(row.subtotal_cents),
                money_column(row.adjustments_cents),
                str(row.share_bp),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.heavy} of {total.invoices} corrected bills were rewritten past a fifth of what "
        "they billed",
    )
    payload = {
        "invoices": [{**asdict(row), "share_bp": row.share_bp} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no bill was corrected")
