"""One credit line per tenant, built from the reports that already answer parts of it.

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
    scorecard_by_property_csv,
    scorecard_by_state_csv,
    scorecard_concerns_csv,
    scorecard_csv,
)
from leasewright.service.scorecard import ScorecardService, by_concerns, by_state

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("scorecard")
@AS_OF_OPTION
@click.option(
    "--from", "from_date", default=None, type=DAY, help="First day of the payment window."
)
@click.option("--to", "to_date", default=None, type=DAY, help="Last day of the payment window.")
@PROPERTY_OPTION
@click.option("--watch-only", is_flag=True, help="Only the tenants with something against them.")
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the scorecard up per property instead of listing every tenant.",
)
@click.option(
    "--by-concerns",
    "by_concerns_flag",
    is_flag=True,
    help="Add the card up by how many views flag a tenant instead of listing every tenant.",
)
@click.option(
    "--by-state",
    "by_state_flag",
    is_flag=True,
    help="Add the card up per state instead of listing every tenant.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_scorecard(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    from_date: datetime | None,
    to_date: datetime | None,
    property_code: str | None,
    watch_only: bool,
    by_property_flag: bool,
    by_state_flag: bool,
    by_concerns_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What each tenant owes, how late they pay, what is uncovered and how thin the cover is."""
    day = app.day_of(as_of)
    service = ScorecardService(app.database, app.audit)
    rows = service.rows(
        as_of=day,
        from_date=day if from_date is None else from_date.date(),
        to_date=day if to_date is None else to_date.date(),
        property_code=property_code,
    )
    if by_concerns_flag:
        groups = by_concerns(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, scorecard_concerns_csv(groups), unit="groups")
        body = table(
            ["concerns", "tenants", "owed", "uncovered"],
            [
                [
                    str(item.concerns),
                    str(item.tenants),
                    money_column(item.outstanding_cents),
                    money_column(item.uncovered_cents),
                ]
                for item in groups
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, groups, body or "no tenant is on the roll")
    if by_state_flag:
        states = by_state(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, scorecard_by_state_csv(states), unit="states")
        body = table(
            ["state", "tenants", "owed", "uncovered"],
            [
                [
                    item.state,
                    str(item.tenants),
                    money_column(item.outstanding_cents),
                    money_column(item.uncovered_cents),
                ]
                for item in states
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, states, body or "no tenant is on the card")
    if by_property_flag:
        totals = service.by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, scorecard_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "tenants", "on watch", "owed", "uncovered"],
            [
                [
                    item.property_code,
                    str(item.tenants),
                    str(item.watching),
                    money_column(item.outstanding_cents),
                    money_column(item.uncovered_cents),
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, totals, body or "no tenant is on the card")
    if watch_only:
        rows = [row for row in rows if row.state == "watch"]
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, scorecard_csv(rows), unit="tenants")
    body = table(
        ["tenant", "property", "owed", "average late", "uncovered", "cover (months)", "state"],
        [
            [
                row.tenant,
                row.property_code,
                money_column(row.outstanding_cents),
                str(row.average_days_late),
                money_column(row.uncovered_cents),
                f"{row.thinnest_cover_months_bp / 10000:.2f}",
                row.state,
            ]
            for row in rows
        ],
    )
    if rows:
        watching = sum(1 for row in rows if row.state == "watch")
        body = section(body, f"{watching} tenant(s) with something against them")
    payload = [{**asdict(row), "state": row.state} for row in rows]
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "no tenant is on the books")


GROUPS = ()
