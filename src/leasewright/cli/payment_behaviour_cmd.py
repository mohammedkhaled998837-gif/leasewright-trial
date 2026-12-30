"""How each tenant actually pays, over a window of applications.

Its own module rather than another command on `payment_cmd`, which records the money rather than
reporting the habit.
"""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    behaviour_by_band_csv,
    behaviour_by_property_csv,
    behaviour_worst_csv,
    payment_behaviour_csv,
)
from leasewright.service.payment_behaviour import PaymentBehaviourService, by_band, by_property
from leasewright.service.payment_behaviour import by_worst as behaviour_by_worst

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("payment-behaviour")
@click.option("--from", "from_date", required=True, type=DAY, help="First applied day.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last applied day.")
@PROPERTY_OPTION
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the tenants by how late they pay on average instead of listing them.",
)
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the same history up per property instead of listing every tenant.",
)
@click.option(
    "--by-worst",
    "by_worst_flag",
    is_flag=True,
    help="Band the tenants by how late their worst payment was instead of the average.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_payment_behaviour(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property_flag: bool,
    by_worst_flag: bool,
    by_band_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """How late each tenant pays, on average and at worst, and how often on time."""
    rows = PaymentBehaviourService(app.database, app.audit).rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    if by_worst_flag:
        worst_bands = behaviour_by_worst(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, behaviour_worst_csv(worst_bands), unit="bands")
        body = table(
            ["worst payment", "tenants", "days late"],
            [[item.band, str(item.tenants), str(item.late_days)] for item in worst_bands],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, worst_bands, body or "nothing was paid in the window"
        )
    if by_band_flag:
        bands = by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, behaviour_by_band_csv(bands), unit="bands")
        body = table(
            ["band", "tenants", "late days"],
            [[item.band, str(item.rows), str(item.late_days)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "nothing was paid in the window")
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, behaviour_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "tenants", "payments", "on time", "on time %", "worst"],
            [
                [
                    item.property_code,
                    str(item.tenants),
                    str(item.payments),
                    str(item.on_time),
                    f"{item.on_time_bp / 100:.1f}",
                    str(item.worst_days_late),
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "tenants": item.tenants,
                    "payments": item.payments,
                    "on_time": item.on_time,
                    "on_time_bp": item.on_time_bp,
                    "worst_days_late": item.worst_days_late,
                }
                for item in totals
            ],
            body or "no payment settled in this window",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, payment_behaviour_csv(rows), unit="tenants")
    body = table(
        ["tenant", "property", "payments", "on time", "on time %", "average late", "worst"],
        [
            [
                row.tenant,
                row.property_code,
                str(row.payments),
                str(row.on_time),
                f"{row.on_time_bp / 100:.1f}",
                str(row.average_days_late),
                str(row.worst_days_late),
            ]
            for row in rows
        ],
    )
    if rows:
        late = sum(1 for row in rows if row.average_days_late > 0)
        body = section(body, f"{late} tenant(s) pay late on average")
    return EXIT_ANSWERED, choose(
        app.json_mode, rows, body or "no payment was applied in this window"
    )


GROUPS = ()
