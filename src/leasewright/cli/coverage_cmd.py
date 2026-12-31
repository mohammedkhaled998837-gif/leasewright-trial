"""How many months of rent each lease's cover would pay for.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    coverage_band_csv,
    coverage_by_property_csv,
    coverage_csv,
    coverage_tenant_csv,
)
from leasewright.service.coverage import CoverageService
from leasewright.service.coverage import by_band as coverage_by_band
from leasewright.service.coverage import by_tenant as coverage_by_tenant


@report_group.command("coverage")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option("--thin-only", is_flag=True, help="Only the leases below the office policy.")
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the cover up per tenant instead of listing every lease.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the leases by the cover behind them instead of listing each one.",
)
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the cover up per property instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_coverage(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    thin_only: bool,
    by_property_flag: bool,
    by_band_flag: bool,
    by_tenant_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """The months of rent each lease's deposit and guarantee would cover."""
    service = CoverageService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if by_tenant_flag:
        tenants = coverage_by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, coverage_tenant_csv(tenants), unit="tenants")
        body = table(
            ["tenant", "leases", "thin", "thinnest cover", "rent"],
            [
                [
                    item.tenant,
                    str(item.leases),
                    str(item.thin),
                    f"{item.thinnest_months_bp / 10_000:.1f} m",
                    money_column(item.rent_cents),
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, tenants, body or "no lease is running")
    if by_band_flag:
        bands = coverage_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, coverage_band_csv(bands), unit="bands")
        body = table(
            ["cover", "leases", "thin", "rent"],
            [
                [item.band, str(item.leases), str(item.thin), money_column(item.rent_cents)]
                for item in bands
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "no lease is running")
    if by_property_flag:
        totals = service.by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, coverage_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "leases", "thin", "rent", "covered"],
            [
                [
                    item.property_code,
                    str(item.leases),
                    str(item.thin),
                    money_column(item.rent_cents),
                    money_column(item.covered_cents),
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, totals, body or "nothing is running")
    if thin_only:
        rows = [row for row in rows if row.is_thin]
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, coverage_csv(rows), unit="leases")
    body = table(
        ["lease", "tenant", "property", "rent", "deposit", "guarantee", "cover (months)"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                money_column(row.rent_cents),
                money_column(row.deposit_cents),
                money_column(row.guarantee_cents),
                f"{row.cover_months_bp / 10000:.2f}",
            ]
            for row in rows
        ],
    )
    if rows:
        thin = sum(1 for row in rows if row.is_thin)
        body = section(body, f"{thin} lease(s) sit below two months of cover")
    payload = [
        {**asdict(row), "covered_cents": row.covered_cents, "is_thin": row.is_thin} for row in rows
    ]
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "nothing is running")


GROUPS = ()
