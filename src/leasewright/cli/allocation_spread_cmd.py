"""How evenly a pool's cost lands on the tenants it is spread over.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import allocation_spread_csv
from leasewright.service.allocation_spread import AllocationSpreadService


@report_group.command("cam-spread")
@click.option("--year", "fiscal_year", default=None, type=int, help="Only this fiscal year.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_cam_spread(
    app: AppContext,
    fiscal_year: int | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The spread of the per-square-metre cost across the leases in each pool."""
    service = AllocationSpreadService(app.database, app.audit)
    rows = service.rows(fiscal_year=fiscal_year, property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, allocation_spread_csv(rows), unit="pools")
    body = table(
        ["pool", "year", "leases", "lowest", "highest", "spread"],
        [
            [
                row.pool_name,
                str(row.fiscal_year),
                str(row.leases),
                money_column(row.lowest_per_sqm_cents),
                money_column(row.highest_per_sqm_cents),
                "even" if row.is_even else f"{row.spread_bp / 100:.1f}%",
            ]
            for row in rows
        ],
    )
    uneven = sum(1 for row in rows if not row.is_even)
    answer = (
        table(
            ["pools", "uneven"],
            [[str(len(rows)), str(uneven)]],
        )
        if not rows
        else table(
            ["pool", "year", "leases", "lowest", "highest", "spread"],
            [
                [
                    row.pool_name,
                    str(row.fiscal_year),
                    str(row.leases),
                    money_column(row.lowest_per_sqm_cents),
                    money_column(row.highest_per_sqm_cents),
                    "even" if row.is_even else f"{row.spread_bp / 100:.1f}%",
                ]
                for row in rows
            ],
        )
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, [asdict(row) for row in rows], body or answer or "no pool was allocated"
    )


GROUPS = ()
