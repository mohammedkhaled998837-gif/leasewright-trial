"""The deposits owed back on tenancies that have already ended.

Its own module rather than another command on `lease_deposit_cmd`, which records the movements
rather than reporting what they leave owed.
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
    deposit_return_by_band_csv,
    deposit_return_by_property_csv,
    deposit_return_csv,
    deposit_return_month_csv,
    deposit_return_tenant_csv,
)
from leasewright.service.deposit_return import DepositReturnService, by_band
from leasewright.service.deposit_return import by_month as deposit_return_by_month
from leasewright.service.deposit_return import by_tenant as deposit_return_by_tenant


@report_group.command("deposit-return")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the refunds up per property instead of listing every ended tenancy.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the held deposits up per month the tenancy ended in.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the held deposits up per tenant instead of listing every tenancy.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the ended tenancies by how long the refund has waited.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposit_return(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    by_property_flag: bool,
    by_band_flag: bool,
    by_tenant_flag: bool,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Deposits still held on tenancies that have ended, and what could go back today."""
    service = DepositReturnService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if by_month_flag:
        months = deposit_return_by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, deposit_return_month_csv(months), unit="months"
            )
        body = table(
            ["month ended", "tenancies", "overdue", "held", "could go back"],
            [
                [
                    item.period,
                    str(item.tenancies),
                    str(item.overdue),
                    money_column(item.held_cents),
                    money_column(item.refundable_cents),
                ]
                for item in months
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, months, body or "no deposit is still held on an ended tenancy"
        )
    if by_tenant_flag:
        tenants = deposit_return_by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, deposit_return_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "tenancies", "overdue", "held", "could go back"],
            [
                [
                    item.tenant,
                    str(item.tenancies),
                    str(item.overdue),
                    money_column(item.held_cents),
                    money_column(item.refundable_cents),
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, tenants, body or "no deposit is still held on an ended tenancy"
        )
    if by_band_flag:
        bands = by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, deposit_return_by_band_csv(bands), unit="bands"
            )
        body = table(
            ["band", "leases", "refundable"],
            [[item.band, str(item.leases), money_column(item.refundable_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, bands, body or "no deposit is waiting to go back"
        )
    if by_property_flag:
        totals_by_property = service.by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, deposit_return_by_property_csv(totals_by_property), unit="properties"
            )
        body = table(
            ["property", "leases", "waiting", "held", "refundable"],
            [
                [
                    item.property_code,
                    str(item.leases),
                    str(item.waiting),
                    money_column(item.held_cents),
                    money_column(item.refundable_cents),
                ]
                for item in totals_by_property
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, totals_by_property, body or "no deposit is waiting to go back"
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposit_return_csv(rows), unit="leases")
    body = table(
        ["lease", "tenant", "property", "unit", "ended", "days", "held", "owed", "refundable"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.unit_code,
                row.ended_on.isoformat(),
                str(row.days_since_end),
                money_column(row.held_cents),
                money_column(row.outstanding_cents),
                money_column(row.refundable_cents),
            ]
            for row in rows
        ],
    )
    if rows:
        held, refundable = service.totals(rows)
        waiting = sum(1 for row in rows if row.is_overdue)
        body = section(
            body,
            f"held {money_column(held)}, refundable {money_column(refundable)}, "
            f"{waiting} waiting over a month",
        )
    payload = [
        {
            **asdict(row),
            "refundable_cents": row.refundable_cents,
            "is_overdue": row.is_overdue,
        }
        for row in rows
    ]
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, body or "no ended tenancy still holds a deposit"
    )


GROUPS = ()
