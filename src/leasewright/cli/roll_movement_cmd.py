"""The roll movement report: the tenancies that began, ended or stepped up in a window.

Its own module rather than another command on `report_cmd`, which is already the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    roll_movement_csv,
    roll_movement_month_csv,
    roll_movement_totals_csv,
)
from leasewright.service.roll_movement import RollMovementService
from leasewright.service.roll_movement import by_month as movement_by_month

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("roll-movement")
@click.option("--from", "from_date", required=True, type=DAY, help="First day of the window.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last day of the window.")
@PROPERTY_OPTION
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the movement up per month instead of listing every event.",
)
@click.option(
    "--by-property",
    is_flag=True,
    help="Add the movement up per property instead of listing every event.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_roll_movement(
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property: bool,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Why the roll moved: tenancies in, tenancies out, and rent steps."""
    service = RollMovementService(app.database, app.audit)
    rows = service.movements(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    if by_month_flag:
        months = movement_by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, roll_movement_month_csv(months), unit="months")
        body = table(
            ["month", "started", "ended", "stepped", "roll moved"],
            [
                [
                    item.period,
                    str(item.started),
                    str(item.ended),
                    str(item.stepped),
                    money_column(item.delta_cents),
                ]
                for item in months
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, months, body or "the roll did not move")
    if by_property:
        totals = service.totals(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, roll_movement_totals_csv(totals), unit="properties"
            )
        body = table(
            ["property", "started", "ended", "stepped", "roll moved"],
            [
                [
                    total.property_code,
                    str(total.started),
                    str(total.ended),
                    str(total.stepped),
                    money_column(total.delta_cents),
                ]
                for total in totals
            ],
        )
        moved = sum(total.delta_cents for total in totals)
        answer = section(body, f"the roll moved {money_column(moved)}")
        return EXIT_ANSWERED, choose(
            app.json_mode, {"totals": totals, "delta_cents": moved}, answer
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, roll_movement_csv(rows), unit="events")
    body = table(
        ["date", "event", "property", "unit", "lease", "tenant", "before", "after", "moved"],
        [
            [
                row.on_date.isoformat(),
                row.kind,
                row.property_code,
                row.unit_code,
                row.lease_code,
                row.tenant,
                money_column(row.rent_before_cents),
                money_column(row.rent_after_cents),
                money_column(row.delta_cents),
            ]
            for row in rows
        ],
    )
    if rows:
        moved = sum(row.delta_cents for row in rows)
        body = section(body, f"the roll moved {money_column(moved)}")
    payload = [{**asdict(row), "delta_cents": row.delta_cents} for row in rows]
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, body or "the roll did not move in this window"
    )


GROUPS = ()
