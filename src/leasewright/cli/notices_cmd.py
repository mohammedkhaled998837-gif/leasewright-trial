"""The notice worklist: the day each lease's decision falls due.

Its own module rather than another command on `report_cmd`, which is already past the size where
the next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    notice_dates_by_month_csv,
    notice_dates_by_period_csv,
    notice_dates_by_property_csv,
    notice_dates_by_tenant_csv,
    notices_csv,
)
from leasewright.service.notices import (
    NoticeService,
    by_month,
    by_property,
    by_quarter,
    by_tenant,
)

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("notices")
@AS_OF_OPTION
@click.option("--from", "from_date", default=None, type=DAY, help="First notice date to list.")
@click.option("--to", "to_date", default=None, type=DAY, help="Last notice date to list.")
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Count the notice dates per property instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Count the notice dates per tenant instead of listing every lease.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Count the notice dates per calendar month instead of listing every lease.",
)
@click.option(
    "--by-quarter",
    "by_quarter_flag",
    is_flag=True,
    help="Count the notice dates per calendar quarter instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_notices(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    from_date: datetime | None,
    to_date: datetime | None,
    property_code: str | None,
    by_property_flag: bool,
    by_tenant_flag: bool,
    by_month_flag: bool,
    by_quarter_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """The day each lease's notice falls due, and what is left of the time to serve it."""
    rows = NoticeService(app.database, app.audit).notices(
        as_of=app.day_of(as_of),
        from_date=None if from_date is None else from_date.date(),
        to_date=None if to_date is None else to_date.date(),
        property_code=property_code,
    )
    if by_quarter_flag:
        quarters = by_quarter(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, notice_dates_by_period_csv(quarters), unit="quarters"
            )
        body = table(
            ["quarter", "leases", "overdue"],
            [[item.period, str(item.leases), str(item.overdue)] for item in quarters],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {"period": item.period, "leases": item.leases, "overdue": item.overdue}
                for item in quarters
            ],
            body or "no lease reaches its notice date in this window",
        )
    if by_month_flag:
        months = by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, notice_dates_by_month_csv(months), unit="months"
            )
        body = table(
            ["month", "leases", "overdue"],
            [[item.month, str(item.leases), str(item.overdue)] for item in months],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {"month": item.month, "leases": item.leases, "overdue": item.overdue}
                for item in months
            ],
            body or "no lease reaches its notice date in this window",
        )
    if by_tenant_flag:
        tenants = by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, notice_dates_by_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "leases", "overdue", "soonest"],
            [
                [
                    item.tenant,
                    str(item.leases),
                    str(item.overdue),
                    "overdue" if item.soonest_days_left < 0 else f"{item.soonest_days_left} d",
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
                    "overdue": item.overdue,
                    "soonest_days_left": item.soonest_days_left,
                }
                for item in tenants
            ],
            body or "no lease reaches its notice date in this window",
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, notice_dates_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "leases", "overdue", "soonest"],
            [
                [
                    item.property_code,
                    str(item.leases),
                    str(item.overdue),
                    "overdue" if item.soonest_days_left < 0 else f"{item.soonest_days_left} d",
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "leases": item.leases,
                    "overdue": item.overdue,
                    "soonest_days_left": item.soonest_days_left,
                }
                for item in totals
            ],
            body or "no lease reaches its notice date in this window",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, notices_csv(rows), unit="leases")
    body = table(
        ["notice by", "days left", "lease", "tenant", "property", "unit", "ends", "notice"],
        [
            [
                row.notice_by.isoformat(),
                "overdue" if row.is_overdue else str(row.days_left),
                row.lease_code,
                row.tenant,
                row.property_code,
                row.unit_code,
                row.ends_on.isoformat(),
                f"{row.notice_days} days",
            ]
            for row in rows
        ],
    )
    if rows:
        overdue = sum(1 for row in rows if row.is_overdue)
        body = section(
            body,
            f"{len(rows)} notice(s) in the window, {overdue} already past the day",
        )
    payload = [{**asdict(row), "is_overdue": row.is_overdue} for row in rows]
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, body or "no lease carries a notice in this window"
    )


GROUPS = ()
