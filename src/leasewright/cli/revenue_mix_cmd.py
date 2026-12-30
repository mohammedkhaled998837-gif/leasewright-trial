"""What the billing in a window was made of, by charge kind."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    revenue_mix_by_period_csv,
    revenue_mix_by_property_csv,
    revenue_mix_csv,
)
from leasewright.service.revenue_mix import RevenueMixService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("revenue-mix")
@click.option("--from", "from_date", required=True, type=DAY, help="First period start.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last period start.")
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Cut the window per property instead of by kind of charge.",
)
@click.option(
    "--by-month",
    "by_month",
    is_flag=True,
    help="Cut the window per calendar month instead of by kind of charge.",
)
@click.option(
    "--by-quarter",
    "by_quarter",
    is_flag=True,
    help="Cut the window per calendar quarter instead of by kind of charge.",
)
@click.option(
    "--by-year",
    "by_year",
    is_flag=True,
    help="Cut the window per calendar year instead of by kind of charge.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_revenue_mix(
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property_flag: bool,
    by_month: bool,
    by_quarter: bool,
    by_year: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """How much of the window was rent, how much was recovered cost, and how much carried tax."""
    service = RevenueMixService(app.database, app.audit)
    if by_month or by_quarter or by_year:
        per_period = 1 if by_month else 3 if by_quarter else 12
        periods = service.by_period(
            from_date=from_date.date(),
            to_date=to_date.date(),
            property_code=property_code,
            months_per_period=per_period,
        )
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, revenue_mix_by_period_csv(periods), unit="periods"
            )
        body = table(
            ["period", "lines", "leases", "billed", "taxable", "of it taxable"],
            [
                [
                    item.period,
                    str(item.lines),
                    str(item.leases),
                    money_column(item.billed_cents),
                    money_column(item.taxable_cents),
                    f"{item.taxable_bp / 100:.1f}%",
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
                    "leases": item.leases,
                    "billed_cents": item.billed_cents,
                    "taxable_cents": item.taxable_cents,
                    "taxable_bp": item.taxable_bp,
                }
                for item in periods
            ],
            body or "nothing was billed here",
        )
    if by_property_flag:
        properties = service.by_property(
            from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
        )
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, revenue_mix_by_property_csv(properties), unit="properties"
            )
        body = table(
            ["property", "lines", "leases", "billed", "rent", "recovered", "rent %"],
            [
                [
                    item.property_code,
                    str(item.lines),
                    str(item.leases),
                    money_column(item.billed_cents),
                    money_column(item.rent_cents),
                    money_column(item.recovered_cents),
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
                    "lines": item.lines,
                    "leases": item.leases,
                    "billed_cents": item.billed_cents,
                    "rent_cents": item.rent_cents,
                    "recovered_cents": item.recovered_cents,
                    "taxable_cents": item.taxable_cents,
                    "rent_bp": item.rent_bp,
                }
                for item in properties
            ],
            body or "nothing was billed here",
        )
    rows = service.rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, revenue_mix_csv(rows), unit="kinds")
    total = service.total(rows)
    body = table(
        ["kind", "lines", "leases", "billed", "share", "taxable", "of it taxable"],
        [
            [
                row.kind,
                str(row.lines),
                str(row.leases),
                money_column(row.billed_cents),
                f"{total.share_bp(row.billed_cents) / 100:.1f}%",
                money_column(row.taxable_cents),
                f"{row.taxable_bp / 100:.1f}%",
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(
            body,
            f"{len(rows)} kind(s)  {money_column(total.billed_cents)} over {total.lines} line(s)",
        )
    payload = {
        "kinds": [
            {**asdict(row), "exempt_cents": row.exempt_cents, "taxable_bp": row.taxable_bp}
            for row in rows
        ],
        "billed_cents": total.billed_cents,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "nothing was billed here")


GROUPS = ()
