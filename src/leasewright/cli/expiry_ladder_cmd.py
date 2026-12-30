"""The expiry ladder: how much rent rolls off in each coming year.

Its own module rather than another command on `report_cmd`, which is already past the size where
the next report belongs somewhere else.
"""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    expiry_by_property_csv,
    expiry_ladder_csv,
    expiry_month_csv,
    expiry_rows_csv,
    expiry_tenant_csv,
)
from leasewright.service.expiry_ladder import ExpiryLadderService
from leasewright.service.expiry_ladder import by_month as expiry_by_month
from leasewright.service.expiry_ladder import by_tenant as expiry_by_tenant


@report_group.command("expiry-ladder")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--by-lease",
    is_flag=True,
    help="List the leases under the ladder instead of the years.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the roll-off up per month a lease ends in instead of per year.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the roll-off up per tenant instead of per year.",
)
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the roll-off up per property instead of per year.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_expiry_ladder(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    by_lease: bool,
    by_property_flag: bool,
    by_tenant_flag: bool,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """How much of the rent on the roll today stops on its own in each coming year."""
    service = ExpiryLadderService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if by_month_flag:
        months = expiry_by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, expiry_month_csv(months), unit="months")
        body = table(
            ["month", "leases", "rent stopping"],
            [[item.period, str(item.leases), money_column(item.rent_cents)] for item in months],
        )
        return EXIT_ANSWERED, choose(app.json_mode, months, body or "nothing stops")
    if by_tenant_flag:
        tenants = expiry_by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, expiry_tenant_csv(tenants), unit="tenants")
        body = table(
            ["tenant", "leases", "rent stopping"],
            [[item.tenant, str(item.leases), money_column(item.rent_cents)] for item in tenants],
        )
        return EXIT_ANSWERED, choose(app.json_mode, tenants, body or "nothing stops")
    if by_property_flag:
        totals = service.by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, expiry_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "leases", "roll off", "share"],
            [
                [
                    total.property_code,
                    str(total.leases),
                    money_column(total.rent_cents),
                    f"{total.share_bp / 100:.1f}%",
                ]
                for total in totals
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, totals, body or "nothing is running")
    if by_lease:
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, expiry_rows_csv(rows), unit="leases")
        body = table(
            ["lease", "tenant", "property", "ends", "year", "rent"],
            [
                [
                    row.lease_code,
                    row.tenant,
                    row.property_code,
                    "open" if row.ends_on is None else row.ends_on.isoformat(),
                    row.year,
                    money_column(row.rent_cents),
                ]
                for row in rows
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, rows, body or "nothing is running")
    ladder = service.ladder(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, expiry_ladder_csv(ladder), unit="years")
    body = table(
        ["year", "leases", "rent", "share %"],
        [
            [
                bucket.year,
                str(bucket.leases),
                money_column(bucket.rent_cents),
                f"{bucket.share_bp / 100:.1f}",
            ]
            for bucket in ladder
        ],
    )
    if ladder:
        rolling = sum(bucket.rent_cents for bucket in ladder if bucket.year != "open ended")
        body = section(body, f"rolls off in a stated year  {money_column(rolling)}")
    return EXIT_ANSWERED, choose(app.json_mode, ladder, body or "nothing is running")


GROUPS = ()
