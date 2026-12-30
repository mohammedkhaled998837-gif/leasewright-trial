"""The amount a charge states against the amount the last bill charged for it."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import charge_vs_line_csv
from leasewright.service.charge_vs_line import ChargeLineService


@report_group.command("charge-vs-line")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_charge_vs_line(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which live charges a bill is still charging at an older figure."""
    service = ChargeLineService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, charge_vs_line_csv(rows), unit="charges")
    body = table(
        ["lease", "code", "frequency", "charge", "last bill", "gap"],
        [
            [
                row.lease_code,
                row.charge_code,
                row.frequency,
                money_column(row.charge_cents),
                "-" if row.line_cents is None else money_column(row.line_cents),
                money_column(row.gap_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.behind} of {total.charges} live charges are billed at an older figure, "
        f"{money_column(total.gap_cents)} a period",
    )
    payload = {
        "charges": [{**asdict(row), "gap_cents": row.gap_cents} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no charge is live")
