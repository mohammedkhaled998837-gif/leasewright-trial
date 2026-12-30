"""The deposits still held on leases that have ended."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    deposit_refund_queue_csv,
    refunds_by_age_csv,
    refunds_by_band_csv,
    refunds_by_period_csv,
    refunds_by_property_csv,
    refunds_by_tenant_csv,
)
from leasewright.service.deposit_refund_queue import (
    DepositRefundQueueService,
    by_age,
    by_period,
    by_property,
    by_tenant,
)
from leasewright.service.deposit_refund_queue import by_band as refund_by_band


@report_group.command("deposit-refund-queue")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the held deposits up per property instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the held deposits up per tenant instead of listing every lease.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the refunds by how long the tenant has waited instead of listing them.",
)
@click.option(
    "--by-age",
    "by_age_flag",
    is_flag=True,
    help="Band the held deposits by how long the tenant has waited.",
)
@click.option(
    "--by-quarter",
    "by_quarter",
    is_flag=True,
    help="Group the held deposits by the quarter the term ended in.",
)
@click.option(
    "--by-year",
    "by_year",
    is_flag=True,
    help="Group the held deposits by the year the term ended in.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposit_refund_queue(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    by_property_flag: bool,
    by_tenant_flag: bool,
    by_band_flag: bool,
    by_age_flag: bool,
    by_quarter: bool,
    by_year: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Which ended leases still hold the tenant's deposit, and for how long they have held it."""
    service = DepositRefundQueueService(app.database, app.audit)
    rows = service.queue(as_of=app.day_of(as_of), property_code=property_code)
    if by_quarter or by_year:
        periods = by_period(rows, months_per_period=3 if by_quarter else 12)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, refunds_by_period_csv(periods), unit="periods")
        body = table(
            ["term ended", "leases", "held"],
            [[item.period, str(item.leases), money_column(item.held_cents)] for item in periods],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {"period": item.period, "leases": item.leases, "held_cents": item.held_cents}
                for item in periods
            ],
            body or "no ended lease still holds a deposit",
        )
    if by_band_flag:
        bands = refund_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, refunds_by_band_csv(bands), unit="bands")
        body = table(
            ["band", "refunds", "held"],
            [[item.band, str(item.refunds), money_column(item.held_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "no refund is waiting")
    if by_age_flag:
        ages = by_age(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, refunds_by_age_csv(ages), unit="bands")
        held_total = sum(item.held_cents for item in ages) or 1
        body = table(
            ["waited", "leases", "held", "share"],
            [
                [
                    item.bucket,
                    str(item.leases),
                    money_column(item.held_cents),
                    f"{item.held_cents * 100 // held_total:.1f}%",
                ]
                for item in ages
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {"bucket": item.bucket, "leases": item.leases, "held_cents": item.held_cents}
                for item in ages
            ],
            body or "no ended lease still holds a deposit",
        )
    if by_tenant_flag:
        tenants = by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, refunds_by_tenant_csv(tenants), unit="tenants")
        body = table(
            ["tenant", "leases", "held", "longest"],
            [
                [
                    item.tenant,
                    str(item.leases),
                    money_column(item.held_cents),
                    f"{item.longest_days_since_end} d",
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
                    "held_cents": item.held_cents,
                    "longest_days_since_end": item.longest_days_since_end,
                }
                for item in tenants
            ],
            body or "no ended lease still holds a deposit",
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, refunds_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "leases", "held", "deducted", "longest"],
            [
                [
                    item.property_code,
                    str(item.leases),
                    money_column(item.held_cents),
                    money_column(item.deducted_cents),
                    f"{item.longest_days_since_end} d",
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
                    "held_cents": item.held_cents,
                    "deducted_cents": item.deducted_cents,
                    "longest_days_since_end": item.longest_days_since_end,
                }
                for item in totals
            ],
            body or "no ended lease still holds a deposit",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposit_refund_queue_csv(rows), unit="leases")
    held, overdue = service.totals(rows)
    body = table(
        ["lease", "tenant", "property", "status", "ended", "days", "deducted", "to refund"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.status,
                row.ended_on.isoformat(),
                str(row.days_since_end),
                money_column(row.deducted_cents),
                money_column(row.held_cents),
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(
            body,
            f"{len(rows)} lease(s)  {money_column(held)} to refund  {overdue} waiting past a month",
        )
    payload = {
        "leases": [{**asdict(row), "is_overdue": row.is_overdue} for row in rows],
        "held_cents": held,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "no ended lease holds a deposit")


GROUPS = ()
