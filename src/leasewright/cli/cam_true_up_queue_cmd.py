"""The CAM pools that still have money to recover, largest balance first."""

from __future__ import annotations

from dataclasses import asdict

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    cam_true_up_band_csv,
    cam_true_up_queue_csv,
    cam_true_up_queue_status_csv,
    true_ups_by_property_csv,
    true_ups_by_year_csv,
)
from leasewright.service.cam_true_up_queue import (
    CamTrueUpQueueService,
    by_property,
    by_year,
)
from leasewright.service.cam_true_up_queue import by_band as cam_true_up_by_band
from leasewright.service.cam_true_up_queue import by_status as cam_true_up_by_status


@report_group.command("cam-true-up-queue")
@PROPERTY_OPTION
@click.option("--year", "fiscal_year", default=None, type=int, help="Only this fiscal year.")
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the open balances up per property instead of listing every pool.",
)
@click.option(
    "--by-year",
    "by_year_flag",
    is_flag=True,
    help="Add the open balances up per fiscal year instead of listing every pool.",
)
@click.option(
    "--by-status",
    "by_status_flag",
    is_flag=True,
    help="Add the pools up per pool status instead of listing every pool.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the pools by how much is still to recover instead of listing every one.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_cam_true_up_queue(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    property_code: str | None,
    fiscal_year: int | None,
    by_property_flag: bool,
    by_year_flag: bool,
    by_band_flag: bool,
    by_status_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Which pools still have money to recover, and what each one still has to bill."""
    service = CamTrueUpQueueService(app.database, app.audit)
    rows = service.queue(property_code=property_code, fiscal_year=fiscal_year)
    if by_year_flag:
        years = by_year(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, true_ups_by_year_csv(years), unit="years")
        body = table(
            ["year", "pools", "cost", "open", "recovered %"],
            [
                [
                    str(item.fiscal_year),
                    str(item.pools),
                    money_column(item.total_cents),
                    money_column(item.open_cents),
                    f"{item.recovered_bp / 100:.1f}",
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
                    "open_cents": item.open_cents,
                    "recovered_bp": item.recovered_bp,
                }
                for item in years
            ],
            body or "every pool is fully billed",
        )
    if by_status_flag:
        statuses = cam_true_up_by_status(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, cam_true_up_queue_status_csv(statuses), unit="statuses"
            )
        body = table(
            ["status", "pools", "cost", "still open"],
            [
                [
                    item.status,
                    str(item.pools),
                    money_column(item.total_cents),
                    money_column(item.open_cents),
                ]
                for item in statuses
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, statuses, body or "no pool is open")
    if by_band_flag:
        bands = cam_true_up_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, cam_true_up_band_csv(bands), unit="bands")
        body = table(
            ["band", "pools", "open"],
            [[item.band, str(item.pools), money_column(item.open_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "no pool is open")
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, true_ups_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "pools", "cost", "billed", "open", "recovered %"],
            [
                [
                    item.property_code,
                    str(item.pools),
                    money_column(item.total_cents),
                    money_column(item.billed_cents),
                    money_column(item.open_cents),
                    f"{item.recovered_bp / 100:.1f}",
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
                    "open_cents": item.open_cents,
                    "recovered_bp": item.recovered_bp,
                }
                for item in totals
            ],
            body or "every pool is fully billed",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cam_true_up_queue_csv(rows), unit="pools")
    count, open_cents, waiting = service.totals(rows)
    body = table(
        ["property", "year", "pool", "status", "cost", "billed", "open", "recovered"],
        [
            [
                row.property_code,
                str(row.fiscal_year),
                row.name,
                row.status,
                money_column(row.total_cents),
                money_column(row.billed_cents),
                money_column(row.open_cents),
                f"{row.recovered_bp / 100:.1f}%",
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(
            body,
            f"{count} pool(s)  {money_column(open_cents)} still to recover"
            f"  {waiting} still to true up",
        )
    payload = {
        "pools": [
            {**asdict(row), "recovered_bp": row.recovered_bp, "needs_true_up": row.needs_true_up}
            for row in rows
        ],
        "open_cents": open_cents,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "no pool has money open")


GROUPS = ()
