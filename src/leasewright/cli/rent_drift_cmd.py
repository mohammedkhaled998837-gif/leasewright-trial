"""The rent the lease states against the rent its charges bill."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import rent_drift_csv
from leasewright.service.rent_drift import RentDriftService


@report_group.command("rent-drift")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_rent_drift(
    app: AppContext, as_of: datetime | None, property_code: str | None, csv_path: str | None
) -> tuple[int, str]:
    """Which leases are billed rent other than the rent their own file states."""
    service = RentDriftService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, rent_drift_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "tenant", "stated", "billed", "drift"],
        [
            [
                row.lease_code,
                row.property_code,
                row.tenant,
                money_column(row.stated_cents),
                money_column(row.billed_cents),
                money_column(row.drift_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.drifted} of {total.leases} leases are billed other than their file: "
        f"{money_column(total.over_cents)} a month over, {money_column(total.under_cents)} under",
    )
    payload = {
        "leases": [{**asdict(row), "drift_cents": row.drift_cents} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease is running")
