"""Invoices that carry taxable lines and no tax."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import tax_missing_csv
from leasewright.service.tax_missing import MissingTaxService


@report_group.command("tax-missing")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_tax_missing(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which bills billed taxable lines and charged no tax on them."""
    service = MissingTaxService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, tax_missing_csv(rows), unit="invoices")
    body = table(
        ["invoice", "lease", "period", "taxable", "tax"],
        [
            [
                row.number,
                row.lease_code,
                row.period_start.isoformat(),
                money_column(row.taxable_cents),
                money_column(row.tax_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.missing} bills carry {money_column(total.taxable_cents)} of taxable charges and "
        "no tax",
    )
    payload = {"invoices": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no taxable line went untaxed")
