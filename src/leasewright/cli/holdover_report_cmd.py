"""The report of tenants still in the space after their term ended.

Kept in its own module rather than added to :mod:`report_cmd`, which is already at the size
where the next command belongs somewhere else.
"""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import holdover_band_csv, holdover_csv, holdover_month_csv, totals_csv
from leasewright.service.holdover import HoldoverService
from leasewright.service.holdover import by_band as holdover_by_band
from leasewright.service.holdover import by_month as holdover_by_month
from leasewright.service.totals import sum_by


@report_group.command("holdover")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--min-days",
    default=1,
    show_default=True,
    type=click.IntRange(min=1),
    help="Only leases that have run over for at least this many days.",
)
@click.option(
    "--only-marked",
    is_flag=True,
    help="Only leases somebody moved into holdover, not the ones that just ran over.",
)
@click.option(
    "--by-property",
    is_flag=True,
    help="Add the overruns up per property instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant",
    is_flag=True,
    help="Add the overruns up per tenant instead of listing every lease.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Count the overruns by the month the term ended in instead of listing every lease.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the overruns by how long the tenant has stayed past the term.",
)
@csv_option("Write the list to a spreadsheet instead of printing it.")
@pass_app
def report_holdover(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    min_days: int,
    only_marked: bool,
    by_property: bool,
    by_tenant: bool,
    by_band_flag: bool,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Leases past their end date that are still occupying, and what each one still owes."""
    target = app.day_of(as_of)
    rows = HoldoverService(app.database, app.audit).holdover(
        as_of=target, property_code=property_code, min_days=min_days
    )
    if only_marked:
        rows = [row for row in rows if row.is_marked]
    if by_month_flag:
        months = holdover_by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, holdover_month_csv(months), unit="months")
        body = table(
            ["month", "leases", "rent a month"],
            [[item.month, str(item.leases), money_column(item.rent_cents)] for item in months],
        )
        return EXIT_ANSWERED, choose(app.json_mode, months, body or "no lease has run over")
    if by_band_flag:
        bands = holdover_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, holdover_band_csv(bands), unit="bands")
        body = table(
            ["band", "leases", "rent a month"],
            [[item.band, str(item.leases), money_column(item.rent_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "no lease has run over")
    if by_tenant:
        tenants = sum_by(rows, key="tenant", value="outstanding_cents")
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, totals_csv(tenants), unit="tenants")
        text = table(
            ["tenant", "leases", "owed"],
            [[item.key, str(item.rows), money_column(item.total)] for item in tenants],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, tenants, text or "nothing is running over its term"
        )
    if by_property:
        totals = sum_by(rows, key="property_code", value="outstanding_cents")
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, totals_csv(totals), unit="properties")
        text = table(
            ["property", "leases", "owed"],
            [[item.key, str(item.rows), money_column(item.total)] for item in totals],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, totals, text or "nothing is running over its term"
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, holdover_csv(rows), unit="leases")
    text = table(
        ["lease", "tenant", "property", "unit", "ended", "days over", "status", "owed"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.unit_code,
                row.end_date.isoformat(),
                str(row.days_over),
                row.status,
                money_column(row.outstanding_cents),
            ]
            for row in rows
        ],
    )
    return EXIT_ANSWERED, choose(app.json_mode, rows, text or "nothing is running over its term")
