"""What the empty days cost, priced at the rent each unit asks.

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
from leasewright.io.exports import vacancy_cost_csv
from leasewright.service.vacancy_cost import VacancyCostService, by_property

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("vacancy-cost")
@click.option("--from", "from_date", required=True, type=DAY, help="First day of the window.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last day of the window.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_vacancy_cost(
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The rent the empty days gave up, per unit and per property."""
    service = VacancyCostService(app.database, app.audit)
    rows = service.rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    totals = by_property(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, vacancy_cost_csv(rows), unit="units")
    body = table(
        ["unit", "property", "days empty", "gaps", "rent lost"],
        [
            [
                row.unit_code,
                row.property_code,
                str(row.days),
                str(row.gaps),
                money_column(row.lost_cents),
            ]
            for row in rows
        ],
    )
    per_property = table(
        ["property", "units", "days", "lost"],
        [
            [item.property_code, str(item.units), str(item.days), money_column(item.lost_cents)]
            for item in totals
        ],
    )
    lost = sum(item.lost_cents for item in totals)
    answer = section(body, per_property, f"the empty days cost {money_column(lost)}")
    payload = {
        "units": [asdict(row) for row in rows],
        "properties": [asdict(item) for item in totals],
        "lost_cents": lost,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no unit stood empty")


GROUPS = ()
