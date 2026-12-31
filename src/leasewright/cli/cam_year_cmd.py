"""One property's CAM year in one table, across every pool it carries."""

from __future__ import annotations

import click

from leasewright.cli import AppContext, pass_app
from leasewright.cli.answer import answer_section, answer_table
from leasewright.cli.cam_cmd import cam_group
from leasewright.cli.options import csv_option
from leasewright.cli.render import money_column
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.io.exports import cam_year_csv
from leasewright.service.cam_true_up import CamTrueUpService
from leasewright.service.cam_year import CamYearService


@cam_group.command("true-ups")
@click.option("--pool", "pool_id", default=None, type=int, help="One pool's history.")
@click.option("--lease", "lease_code", default=None, help="One lease's history.")
@pass_app
def cam_true_ups(app: AppContext, pool_id: int | None, lease_code: str | None) -> tuple[int, str]:
    """Every CAM true-up already applied, by pool or by lease."""
    rows = CamTrueUpService(app.database, app.audit).history(pool_id=pool_id, lease_code=lease_code)
    return answer_table(
        app,
        ["applied", "pool", "year", "lease", "invoice", "amount"],
        [
            [
                row.applied_on,
                row.pool_name,
                str(row.fiscal_year),
                row.lease_code,
                row.invoice_number + (" (void)" if row.voided else ""),
                money_column(row.amount_cents),
            ]
            for row in rows
        ],
        payload=rows,
        empty="no true-up has been applied yet",
    )


@cam_group.command("year")
@click.option("--property", "property_code", required=True, help="Property code.")
@click.option("--year", "fiscal_year", required=True, type=int, help="The fiscal year.")
@csv_option("Write the same pools to a spreadsheet instead of printing them.")
@pass_app
def cam_year(
    app: AppContext, property_code: str, fiscal_year: int, csv_path: str | None
) -> tuple[int, str]:
    """Every CAM pool of a property in a year, priced against what it billed."""
    summary = CamYearService(app.database, app.audit).summary(
        property_code=property_code, fiscal_year=fiscal_year
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cam_year_csv(summary), unit="pools")
    return answer_section(
        app,
        ["pool", "status", "total", "billed", "trued up", "open"],
        [
            [
                pool.name,
                pool.status,
                money_column(pool.total_cents),
                money_column(pool.billed_cents),
                money_column(pool.true_up_cents),
                money_column(pool.open_cents),
            ]
            for pool in summary.pools
        ],
        payload=summary,
        footer=(
            f"{len(summary.pools)} pool(s)  total {money_column(summary.total_cents)}"
            f"  billed {money_column(summary.billed_cents)}"
            f"  open {money_column(summary.open_cents)}"
        ),
        empty=f"{property_code} has no CAM pool for {fiscal_year}",
    )
