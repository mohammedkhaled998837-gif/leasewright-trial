"""What the deposits the portfolio holds have earned, per lease and in total."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    deposit_age_csv,
    deposit_interest_band_csv,
    deposit_interest_csv,
    interest_by_period_csv,
    interest_by_property_csv,
    interest_by_tenant_csv,
)
from leasewright.service.deposit_interest import (
    DepositInterestService,
    by_age,
    by_period,
    by_property,
    by_tenant,
)
from leasewright.service.deposit_interest import by_band as deposit_interest_by_band


@report_group.command("deposit-interest")
@AS_OF_OPTION
@click.option(
    "--rate-bp",
    required=True,
    type=click.IntRange(min=0),
    help="Yearly rate in basis points, as the lease or the jurisdiction states it.",
)
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the held deposits up per property instead of listing every lease.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the deposits by how long they have been held instead of listing every lease.",
)
@click.option(
    "--by-age",
    "by_age_flag",
    is_flag=True,
    help="Band the deposits by how long they have been held instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the held deposits up per tenant instead of listing every lease.",
)
@click.option(
    "--by-quarter",
    "by_quarter",
    is_flag=True,
    help="Group the deposits by the quarter they were taken in instead of listing every lease.",
)
@click.option(
    "--by-year",
    "by_year",
    is_flag=True,
    help="Group the deposits by the year they were taken in instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposit_interest(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    rate_bp: int,
    property_code: str | None,
    by_property_flag: bool,
    by_band_flag: bool,
    by_age_flag: bool,
    by_tenant_flag: bool,
    by_quarter: bool,
    by_year: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What each lease's deposit has earned at the rate given, and since when it has been held."""
    service = DepositInterestService(app.database, app.audit)
    rows = service.rows(
        as_of=app.day_of(as_of),
        rate_bp=rate_bp,
        property_code=property_code,
    )
    if by_quarter or by_year:
        periods = by_period(rows, months_per_period=3 if by_quarter else 12)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, interest_by_period_csv(periods), unit="periods"
            )
        body = table(
            ["taken in", "leases", "held", "interest"],
            [
                [
                    item.period,
                    str(item.leases),
                    money_column(item.held_cents),
                    money_column(item.interest_cents),
                ]
                for item in periods
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "period": item.period,
                    "leases": item.leases,
                    "held_cents": item.held_cents,
                    "interest_cents": item.interest_cents,
                }
                for item in periods
            ],
            body or "no deposit is held on this day",
        )
    if by_tenant_flag:
        tenants = by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, interest_by_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "leases", "held", "interest"],
            [
                [
                    item.tenant,
                    str(item.leases),
                    money_column(item.held_cents),
                    money_column(item.interest_cents),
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
                    "interest_cents": item.interest_cents,
                }
                for item in tenants
            ],
            body or "no deposit is held on this day",
        )
    if by_band_flag:
        bands = deposit_interest_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, deposit_interest_band_csv(bands), unit="bands")
        body = table(
            ["band", "leases", "interest"],
            [[item.band, str(item.leases), money_column(item.interest_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "no deposit earns interest")
    if by_age_flag:
        ages = by_age(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, deposit_age_csv(ages), unit="ages")
        held_total = sum(item.held_cents for item in ages) or 1
        body = table(
            ["held for", "leases", "held", "share"],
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
                {
                    "bucket": item.bucket,
                    "leases": item.leases,
                    "held_cents": item.held_cents,
                }
                for item in ages
            ],
            body or "no deposit is held on this day",
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, interest_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "leases", "held", "interest", "longest"],
            [
                [
                    item.property_code,
                    str(item.leases),
                    money_column(item.held_cents),
                    money_column(item.interest_cents),
                    f"{item.longest_months_held} mo",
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
                    "interest_cents": item.interest_cents,
                    "longest_months_held": item.longest_months_held,
                }
                for item in totals
            ],
            body or "no deposit is held on this day",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposit_interest_csv(rows), unit="leases")
    held, interest, past_a_year = service.totals(rows)
    body = table(
        ["lease", "tenant", "property", "held", "since", "months", "rate", "interest"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                money_column(row.held_cents),
                row.held_from.isoformat(),
                str(row.months_held),
                f"{row.rate_bp / 100:.2f}%",
                money_column(row.interest_cents),
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(
            body,
            f"{len(rows)} lease(s)  held {money_column(held)}"
            f"  earned {money_column(interest)}  {past_a_year} held past a year",
        )
    payload = {
        "leases": [{**asdict(row), "is_past_a_year": row.is_past_a_year} for row in rows],
        "held_cents": held,
        "interest_cents": interest,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "no deposit is held")


GROUPS = ()
