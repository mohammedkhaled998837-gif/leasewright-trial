"""What the shared cost asks each tenant per square metre.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import cam_burden_csv
from leasewright.service.cam_burden import CamBurdenService, by_property


@report_group.command("cam-burden")
@click.option("--year", "fiscal_year", default=None, type=int, help="Only this fiscal year.")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_cam_burden(
    app: AppContext,
    fiscal_year: int | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The shared cost each lease carries a square metre for the year."""
    service = CamBurdenService(app.database, app.audit)
    rows = service.rows(fiscal_year=fiscal_year, property_code=property_code)
    totals = by_property(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cam_burden_csv(rows), unit="leases")
    body = table(
        ["lease", "unit", "sqm", "allocated", "per sqm"],
        [
            [
                row.lease_code,
                row.unit_code,
                f"{row.area_milli_sqm / 1000:.1f}",
                money_column(row.amount_cents),
                money_column(row.per_sqm_cents),
            ]
            for row in rows
        ],
    )
    per_property = table(
        ["property", "leases", "allocated", "per sqm"],
        [
            [
                item.property_code,
                str(item.leases),
                money_column(item.allocated_cents),
                money_column(item.per_sqm_cents),
            ]
            for item in totals
        ],
    )
    answer = section(body, per_property)
    payload = {
        "leases": [asdict(row) for row in rows],
        "properties": [asdict(item) for item in totals],
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no pool has been allocated")


GROUPS = ()
