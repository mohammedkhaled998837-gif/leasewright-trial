"""The concession a lease grants against the credit its bills carry."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import abatement_billed_csv
from leasewright.service.abatement_billed import AbatementBilledService


@report_group.command("abatement-billed")
@AS_OF_OPTION
@click.option("--days", default=365, show_default=True, type=click.IntRange(1, 3650))
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_abatement_billed(
    app: AppContext, as_of: datetime | None, days: int, csv_path: str | None
) -> tuple[int, str]:
    """Which concessions the file grants that no bill has credited."""
    service = AbatementBilledService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), days=days)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, abatement_billed_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "concessions", "credit billed"],
        [
            [
                row.lease_code,
                row.property_code,
                str(row.abatements),
                money_column(row.credit_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.unbilled} of {total.leases} leases grant a concession no bill has credited",
    )
    payload = {
        "leases": [{**asdict(row), "is_unbilled": row.is_unbilled} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease grants a concession")
