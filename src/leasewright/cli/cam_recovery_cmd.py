"""How much of each CAM pool came back, from the cost to the cash.

Its own module rather than another command on `cam_report_cmd`, which already carries the budget,
the variance and the reconciliation.
"""

from __future__ import annotations

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    cam_recovery_band_csv,
    cam_recovery_by_status_csv,
    cam_recovery_csv,
    recovery_by_property_csv,
    recovery_by_year_csv,
    unallocated_pools_csv,
)
from leasewright.service.cam_recovery import (
    CamRecoveryService,
    by_property,
    by_year,
    unallocated,
)
from leasewright.service.cam_recovery import by_recovery_band as cam_recovery_by_band


@report_group.command("cam-recovery")
@click.option("--year", "fiscal_year", default=None, type=int, help="Only this fiscal year.")
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the pools up per property instead of listing every pool.",
)
@click.option(
    "--by-year",
    "by_year_flag",
    is_flag=True,
    help="Add the pools up per fiscal year instead of listing every pool.",
)
@click.option(
    "--unallocated-only",
    "unallocated_only",
    is_flag=True,
    help="Only the pools whose cost did not reach the tenants in full.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the pools by how much of their cost never reached a tenant.",
)
@click.option(
    "--by-status",
    "by_status_flag",
    is_flag=True,
    help="Add the pools up per status instead of listing every pool.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_cam_recovery(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    fiscal_year: int | None,
    property_code: str | None,
    by_property_flag: bool,
    by_year_flag: bool,
    by_status_flag: bool,
    by_band_flag: bool,
    unallocated_only: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What each pool cost, what reached a tenant, and how much of that was paid."""
    service = CamRecoveryService(app.database, app.audit)
    rows = service.recovery(fiscal_year=fiscal_year, property_code=property_code)
    if by_band_flag:
        bands = cam_recovery_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, cam_recovery_band_csv(bands), unit="bands")
        body = table(
            ["band", "pools", "never reached a tenant"],
            [[item.band, str(item.pools), money_column(item.unallocated_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "no pool is open")
    if by_status_flag:
        statuses = service.by_status(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, cam_recovery_by_status_csv(statuses), unit="statuses"
            )
        body = table(
            ["status", "pools", "cost", "allocated", "collected"],
            [
                [
                    item.status,
                    str(item.pools),
                    money_column(item.total_cents),
                    money_column(item.allocated_cents),
                    money_column(item.collected_cents),
                ]
                for item in statuses
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, statuses, body or "no pool is open")
    if unallocated_only:
        pools = unallocated(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, unallocated_pools_csv(pools), unit="pools")
        body = table(
            ["property", "year", "pool", "cost", "allocated", "unallocated", "allocated %"],
            [
                [
                    item.property_code,
                    str(item.fiscal_year),
                    item.name,
                    money_column(item.total_cents),
                    money_column(item.allocated_cents),
                    money_column(item.unallocated_cents),
                    f"{item.allocated_bp / 100:.1f}",
                ]
                for item in pools
            ],
        )
        if pools:
            gap = sum(item.unallocated_cents for item in pools)
            body = section(body, f"{len(pools)} pool(s)  {money_column(gap)} unallocated")
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "fiscal_year": item.fiscal_year,
                    "name": item.name,
                    "total_cents": item.total_cents,
                    "allocated_cents": item.allocated_cents,
                    "unallocated_cents": item.unallocated_cents,
                    "allocated_bp": item.allocated_bp,
                }
                for item in pools
            ],
            body or "every pool reached the tenants in full",
        )
    if by_year_flag:
        years = by_year(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, recovery_by_year_csv(years), unit="years")
        body = table(
            ["year", "pools", "cost", "billed", "collected", "recovered %"],
            [
                [
                    str(item.fiscal_year),
                    str(item.pools),
                    money_column(item.total_cents),
                    money_column(item.billed_cents),
                    money_column(item.collected_cents),
                    f"{item.recovery_bp / 100:.1f}",
                ]
                for item in years
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "fiscal_year": item.fiscal_year,
                    "pools": item.pools,
                    "total_cents": item.total_cents,
                    "billed_cents": item.billed_cents,
                    "collected_cents": item.collected_cents,
                    "recovery_bp": item.recovery_bp,
                }
                for item in years
            ],
            body or "no CAM pool is on file",
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, recovery_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "pools", "cost", "billed", "collected", "recovered %"],
            [
                [
                    item.property_code,
                    str(item.pools),
                    money_column(item.total_cents),
                    money_column(item.billed_cents),
                    money_column(item.collected_cents),
                    f"{item.recovery_bp / 100:.1f}",
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "pools": item.pools,
                    "total_cents": item.total_cents,
                    "billed_cents": item.billed_cents,
                    "collected_cents": item.collected_cents,
                    "recovery_bp": item.recovery_bp,
                }
                for item in totals
            ],
            body or "no CAM pool is on file",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cam_recovery_csv(rows), unit="pools")
    body = table(
        ["property", "year", "pool", "cost", "allocated", "billed", "collected", "recovered %"],
        [
            [
                row.property_code,
                str(row.fiscal_year),
                row.name,
                money_column(row.total_cents),
                money_column(row.allocated_cents),
                money_column(row.billed_cents),
                money_column(row.collected_cents),
                f"{row.collection_bp / 100:.1f}",
            ]
            for row in rows
        ],
    )
    return EXIT_ANSWERED, choose(app.json_mode, rows, body or "no CAM pool is on file")


GROUPS = ()
