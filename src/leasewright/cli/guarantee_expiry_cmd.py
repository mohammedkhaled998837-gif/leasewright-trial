"""The guarantees that run out inside a window, with what they stand behind.

Its own module rather than another command on `report_cmd`, which is already past the size where
the next report belongs somewhere else.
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
    guarantee_expiry_by_band_csv,
    guarantee_expiry_by_property_csv,
    guarantee_expiry_csv,
    guarantee_expiry_month_csv,
    guarantee_expiry_tenant_csv,
)
from leasewright.service.guarantee_expiry import GuaranteeExpiryService, by_band
from leasewright.service.guarantee_expiry import by_month as guarantee_by_month
from leasewright.service.guarantee_expiry import by_tenant as guarantee_by_tenant

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("guarantee-expiry")
@AS_OF_OPTION
@click.option("--from", "from_date", required=True, type=DAY, help="First expiry date.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last expiry date.")
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the lapsing guarantees up per property instead of listing every lease.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the lapses up per month they fall in instead of listing every guarantee.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the lapses up per tenant instead of listing every guarantee.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the lapsing guarantees by how soon they lapse instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_guarantee_expiry(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property_flag: bool,
    by_band_flag: bool,
    by_tenant_flag: bool,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Which guarantees lapse in the window, and what their leases still owe."""
    service = GuaranteeExpiryService(app.database, app.audit)
    rows = service.expiring(
        as_of=app.day_of(as_of),
        from_date=from_date.date(),
        to_date=to_date.date(),
        property_code=property_code,
    )
    if by_month_flag:
        months = guarantee_by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, guarantee_expiry_month_csv(months), unit="months"
            )
        body = table(
            ["month", "guarantees", "uncapped", "owed behind them"],
            [
                [
                    item.period,
                    str(item.guarantees),
                    str(item.uncapped),
                    money_column(item.outstanding_cents),
                ]
                for item in months
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, months, body or "no guarantee lapses in this window"
        )
    if by_tenant_flag:
        tenants = guarantee_by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, guarantee_expiry_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "guarantees", "uncapped", "owed behind them"],
            [
                [
                    item.tenant,
                    str(item.guarantees),
                    str(item.uncapped),
                    money_column(item.outstanding_cents),
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, tenants, body or "no guarantee lapses in this window"
        )
    if by_band_flag:
        bands = by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, guarantee_expiry_by_band_csv(bands), unit="bands"
            )
        body = table(
            ["band", "guarantees", "uncapped", "owed behind them"],
            [
                [
                    item.band,
                    str(item.guarantees),
                    str(item.uncapped),
                    money_column(item.outstanding_cents),
                ]
                for item in bands
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, bands, body or "no guarantee lapses in this window"
        )
    if by_property_flag:
        totals = service.by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, guarantee_expiry_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "guarantees", "uncapped", "owed behind them"],
            [
                [
                    total.property_code,
                    str(total.guarantees),
                    str(total.uncapped),
                    money_column(total.outstanding_cents),
                ]
                for total in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, totals, body or "no guarantee lapses in this window"
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, guarantee_expiry_csv(rows), unit="guarantees")
    body = table(
        ["expires", "days left", "guarantor", "lease", "tenant", "cap", "owed"],
        [
            [
                row.expires_on.isoformat(),
                str(row.days_left),
                row.guarantor,
                row.lease_code,
                row.tenant,
                "uncapped" if row.is_uncapped else money_column(row.cap_cents or 0),
                money_column(row.outstanding_cents),
            ]
            for row in rows
        ],
    )
    if rows:
        owed = sum(row.outstanding_cents for row in rows)
        body = section(
            body, f"{len(rows)} guarantee(s) lapse, {money_column(owed)} owed behind them"
        )
    payload = [{**asdict(row), "is_uncapped": row.is_uncapped} for row in rows]
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, body or "no guarantee lapses in this window"
    )


GROUPS = ()
