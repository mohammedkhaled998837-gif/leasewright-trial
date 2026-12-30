"""The rent a running lease pays against the rent the unit could get."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import rent_vs_market_csv
from leasewright.service.rent_vs_market import RentMarketService


@report_group.command("rent-vs-market")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_rent_vs_market(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which running leases sit under or above the market rent on their unit."""
    service = RentMarketService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, rent_vs_market_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "unit", "rent", "market", "gap", "gap bp"],
        [
            [
                row.lease_code,
                row.property_code,
                row.unit_code,
                money_column(row.rent_cents),
                money_column(row.market_cents),
                money_column(row.gap_cents),
                str(row.gap_bp),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.under} of {total.leases} leases sit under the market by "
        f"{money_column(total.under_cents)} a month; "
        f"{money_column(total.over_cents)} sits above it",
    )
    payload = {
        "leases": [
            {**asdict(row), "gap_cents": row.gap_cents, "gap_bp": row.gap_bp} for row in rows
        ],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease is running")
