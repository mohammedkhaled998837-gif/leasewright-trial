"""The leases whose last day to give notice is close, and how long is left."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    notice_deadlines_by_band_csv,
    notice_deadlines_by_month_csv,
    notice_deadlines_by_tenant_csv,
    notice_deadlines_csv,
    notices_by_property_csv,
)
from leasewright.service.notice_deadlines import (
    DEFAULT_HORIZON_DAYS,
    NoticeDeadlineService,
    by_band,
    by_month,
    by_property,
    by_tenant,
)


@report_group.command("notice-deadlines")
@AS_OF_OPTION
@click.option(
    "--within-days",
    default=DEFAULT_HORIZON_DAYS,
    show_default=True,
    type=click.IntRange(min=0, max=730),
    help="How far ahead to look for a notice date.",
)
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Count the decisions per property instead of listing every lease.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Count the decisions per month they must be taken in instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Count the decisions per tenant instead of listing every lease.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the decisions by how long is left to act instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_notice_deadlines(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    within_days: int,
    property_code: str | None,
    by_property_flag: bool,
    by_month_flag: bool,
    by_band_flag: bool,
    by_tenant_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Which leases must be decided on soon, and the last day to serve notice."""
    service = NoticeDeadlineService(app.database, app.audit)
    rows = service.rows(
        as_of=app.day_of(as_of), within_days=within_days, property_code=property_code
    )
    if by_tenant_flag:
        tenants = by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, notice_deadlines_by_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "leases", "past due", "soonest"],
            [
                [
                    item.tenant,
                    str(item.leases),
                    str(item.past_due),
                    "gone by" if item.soonest_days_left < 0 else f"{item.soonest_days_left} d",
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, tenants, body or "no lease reaches its notice date in this horizon"
        )
    if by_band_flag:
        bands = by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, notice_deadlines_by_band_csv(bands), unit="bands"
            )
        body = table(
            ["band", "leases", "past due"],
            [[item.band, str(item.leases), str(item.past_due)] for item in bands],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, bands, body or "no lease reaches its notice date in this horizon"
        )
    if by_month_flag:
        months = by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, notice_deadlines_by_month_csv(months), unit="months"
            )
        body = table(
            ["month", "leases", "past due", "soonest"],
            [
                [
                    item.month,
                    str(item.leases),
                    str(item.past_due),
                    "gone by" if item.soonest_days_left < 0 else f"{item.soonest_days_left} d",
                ]
                for item in months
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, months, body or "no lease reaches its notice date in this horizon"
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, notices_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "leases", "past due", "soonest"],
            [
                [
                    item.property_code,
                    str(item.leases),
                    str(item.past_due),
                    "gone by" if item.soonest_days_left < 0 else f"{item.soonest_days_left} d",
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
                    "past_due": item.past_due,
                    "soonest_days_left": item.soonest_days_left,
                }
                for item in totals
            ],
            body or "no lease reaches its notice date in this horizon",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, notice_deadlines_csv(rows), unit="leases")
    count, late, this_month = service.totals(rows)
    body = table(
        ["lease", "tenant", "property", "term ends", "notice", "decide by", "days left"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.end_date.isoformat(),
                f"{row.notice_days} days",
                row.decide_by.isoformat(),
                "gone by" if row.is_past_due else str(row.days_left),
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(
            body,
            f"{count} decision(s)  {late} past their notice date  {this_month} inside the month",
        )
    payload = {
        "leases": [
            {**asdict(row), "is_past_due": row.is_past_due, "is_this_month": row.is_this_month}
            for row in rows
        ],
        "past_due": late,
    }
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, body or "no notice date falls in this window"
    )


GROUPS = ()
