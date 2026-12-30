"""What each lease was billed in a window, split into rent, tax and recovered cost."""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    lease_costs_by_period_csv,
    lease_costs_by_property_csv,
    lease_costs_by_tenant_csv,
    lease_costs_csv,
)
from leasewright.service.lease_costs import LeaseCostService, by_property, by_tenant

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("lease-costs")
@click.option("--from", "from_date", required=True, type=DAY, help="First period start.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last period start.")
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the window up per property instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the window up per tenant instead of listing every lease.",
)
@click.option(
    "--by-quarter",
    "by_quarter",
    is_flag=True,
    help="State the window per calendar quarter instead of lease by lease.",
)
@click.option(
    "--by-year",
    "by_year",
    is_flag=True,
    help="State the window per calendar year instead of lease by lease.",
)
@click.option(
    "--min-billed",
    "min_billed_cents",
    default=0,
    show_default=True,
    type=click.IntRange(min=0),
    help="Only leases billed at least this much.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_lease_costs(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property_flag: bool,
    by_tenant_flag: bool,
    by_quarter: bool,
    by_year: bool,
    min_billed_cents: int,
    csv_path: str | None,
) -> tuple[int, str]:
    """What each lease was billed, and how much of it was rent."""
    rows = LeaseCostService(app.database, app.audit).rows(
        from_date=from_date.date(),
        to_date=to_date.date(),
        property_code=property_code,
        min_billed_cents=min_billed_cents,
    )
    if by_quarter or by_year:
        service = LeaseCostService(app.database, app.audit)
        periods = service.by_period(
            from_date=from_date.date(),
            to_date=to_date.date(),
            property_code=property_code,
            months_per_period=3 if by_quarter else 12,
        )
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, lease_costs_by_period_csv(periods), unit="periods"
            )
        body = table(
            ["period", "lines", "billed", "rent", "recovered", "tax", "rent %"],
            [
                [
                    item.period,
                    str(item.lines),
                    money_column(item.billed_cents),
                    money_column(item.rent_cents),
                    money_column(item.recovered_cents),
                    money_column(item.tax_cents),
                    f"{item.rent_bp / 100:.1f}%",
                ]
                for item in periods
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "period": item.period,
                    "lines": item.lines,
                    "billed_cents": item.billed_cents,
                    "rent_cents": item.rent_cents,
                    "recovered_cents": item.recovered_cents,
                    "tax_cents": item.tax_cents,
                    "rent_bp": item.rent_bp,
                }
                for item in periods
            ],
            body or "nothing was billed in this window",
        )
    if by_tenant_flag:
        tenants = by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, lease_costs_by_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "leases", "billed", "rent", "recovered", "tax", "rent %"],
            [
                [
                    item.tenant,
                    str(item.leases),
                    money_column(item.billed_cents),
                    money_column(item.rent_cents),
                    money_column(item.recovered_cents),
                    money_column(item.tax_cents),
                    f"{item.rent_bp / 100:.1f}%",
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "tenant": item.tenant,
                    "leases": item.leases,
                    "billed_cents": item.billed_cents,
                    "rent_cents": item.rent_cents,
                    "recovered_cents": item.recovered_cents,
                    "tax_cents": item.tax_cents,
                    "rent_bp": item.rent_bp,
                }
                for item in tenants
            ],
            body or "nothing was billed in this window",
        )
    if by_property_flag:
        properties = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, lease_costs_by_property_csv(properties), unit="properties"
            )
        body = table(
            ["property", "leases", "billed", "rent", "recovered", "tax", "rent %"],
            [
                [
                    item.property_code,
                    str(item.leases),
                    money_column(item.billed_cents),
                    money_column(item.rent_cents),
                    money_column(item.recovered_cents),
                    money_column(item.tax_cents),
                    f"{item.rent_bp / 100:.1f}%",
                ]
                for item in properties
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "leases": item.leases,
                    "billed_cents": item.billed_cents,
                    "rent_cents": item.rent_cents,
                    "recovered_cents": item.recovered_cents,
                    "tax_cents": item.tax_cents,
                    "rent_bp": item.rent_bp,
                }
                for item in properties
            ],
            body or "nothing was billed in this window",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, lease_costs_csv(rows), unit="leases")
    body = table(
        ["lease", "tenant", "property", "lines", "billed", "rent", "recovered", "tax", "rent %"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                str(row.lines),
                money_column(row.billed_cents),
                money_column(row.rent_cents),
                money_column(row.recovered_cents),
                money_column(row.tax_cents),
                f"{row.rent_bp / 100:.1f}%",
            ]
            for row in rows
        ],
    )
    if rows:
        billed = sum(row.billed_cents for row in rows)
        rent = sum(row.rent_cents for row in rows)
        body = section(
            body,
            f"{len(rows)} lease(s)  {money_column(billed)} billed  {money_column(rent)} of it rent",
        )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        [
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "lines": row.lines,
                "billed_cents": row.billed_cents,
                "rent_cents": row.rent_cents,
                "recovered_cents": row.recovered_cents,
                "tax_cents": row.tax_cents,
                "rent_bp": row.rent_bp,
            }
            for row in rows
        ],
        body or "nothing was billed in this window",
    )
