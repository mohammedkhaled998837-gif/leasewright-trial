"""The tax flag on an invoice line against the tax flag on its charge code."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import tax_flag_gap_csv
from leasewright.service.tax_flag_gap import TaxFlagService


@report_group.command("tax-flag-gap")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_tax_flag_gap(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which billed lines carry a tax flag their charge code contradicts."""
    service = TaxFlagService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, tax_flag_gap_csv(rows), unit="lines")
    body = table(
        ["invoice", "lease", "code", "amount", "disagrees"],
        [
            [
                row.number,
                row.lease_code,
                row.charge_code,
                money_column(row.amount_cents),
                row.explanation,
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.disagreeing} of {total.lines} billed lines disagree with their code on tax, "
        f"{money_column(total.amount_cents)} of charges",
    )
    payload = {
        "lines": [{**asdict(row), "explanation": row.explanation} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no line has been billed")
