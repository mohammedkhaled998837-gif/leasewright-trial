"""What the leases on the roll are already due in each coming month.

Its own module rather than another command on `report_cmd`, which is already past the size where
the next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import contracted_income_csv, contracted_income_year_csv
from leasewright.service.contracted_income import ContractedIncomeService
from leasewright.service.contracted_income import by_year as contracted_by_year


@report_group.command("contracted-income")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--months",
    default=12,
    show_default=True,
    type=click.IntRange(min=1, max=120),
    help="How many months ahead to state.",
)
@click.option(
    "--by-year",
    "by_year_flag",
    is_flag=True,
    help="Add the contracted income up per calendar year instead of per month.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_contracted_income(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    months: int,
    by_year_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What the running leases are due in each coming month, before anything is billed."""
    rows = ContractedIncomeService(app.database, app.audit).months(
        as_of=app.day_of(as_of), months=months, property_code=property_code
    )
    if by_year_flag:
        years = contracted_by_year(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, contracted_income_year_csv(years), unit="years"
            )
        body = table(
            ["year", "months", "leases", "rent", "charges", "total"],
            [
                [
                    item.year,
                    str(item.months),
                    str(item.leases),
                    money_column(item.rent_cents),
                    money_column(item.charges_cents),
                    money_column(item.rent_cents + item.charges_cents),
                ]
                for item in years
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, years, body or "nothing is contracted")
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, contracted_income_csv(rows), unit="months")
    body = table(
        ["month", "leases", "rent", "charges", "total"],
        [
            [
                row.month,
                str(row.leases),
                money_column(row.rent_cents),
                money_column(row.charges_cents),
                money_column(row.total_cents),
            ]
            for row in rows
        ],
    )
    total = sum(row.total_cents for row in rows)
    answer = section(body, f"contracted over {months} month(s)  {money_column(total)}")
    payload = {
        "months": [{**asdict(row), "total_cents": row.total_cents} for row in rows],
        "total_cents": total,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer)


GROUPS = ()
