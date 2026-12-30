"""How much cost rides on each lease's rent.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import cost_ratio_csv
from leasewright.service.cost_ratio import CostRatioService, by_property

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("cost-ratio")
@click.option("--from", "from_date", required=True, type=DAY, help="First period start.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last period start.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_cost_ratio(
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The non-rent cost each lease carries as a share of its rent."""
    service = CostRatioService(app.database, app.audit)
    rows = service.rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    totals = by_property(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cost_ratio_csv(rows), unit="leases")
    body = table(
        ["lease", "tenant", "rent", "cost", "cost against rent"],
        [
            [
                row.lease_code,
                row.tenant,
                money_column(row.rent_cents),
                money_column(row.cost_cents),
                f"{row.ratio_bp / 100:.1f}%",
            ]
            for row in rows
        ],
    )
    per_property = table(
        ["property", "leases", "rent", "cost", "against rent"],
        [
            [
                item.property_code,
                str(item.leases),
                money_column(item.rent_cents),
                money_column(item.cost_cents),
                f"{item.ratio_bp / 100:.1f}%",
            ]
            for item in totals
        ],
    )
    answer = section(body, per_property)
    payload = {
        "leases": [asdict(row) for row in rows],
        "properties": [asdict(item) for item in totals],
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "nothing was billed")


GROUPS = ()
