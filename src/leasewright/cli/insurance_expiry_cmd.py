"""Insurance charges ending inside a window, and the arrears behind each one."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    insurance_by_band_csv,
    insurance_by_code_csv,
    insurance_by_period_csv,
    insurance_by_property_csv,
    insurance_by_tenant_csv,
    insurance_expiry_csv,
)
from leasewright.service.insurance_expiry import (
    InsuranceExpiryService,
    by_band,
    by_code,
    by_period,
    by_property,
    by_tenant,
)

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("insurance-expiry")
@AS_OF_OPTION
@click.option("--from", "from_date", required=True, type=DAY, help="First end date to include.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last end date to include.")
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Count the lapses per property instead of listing every charge.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Count the lapses per tenant instead of listing every charge.",
)
@click.option(
    "--by-code",
    "by_code_flag",
    is_flag=True,
    help="Add the lapsing charges up per insurance code instead of listing them.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the expiring charges by how soon they lapse instead of listing them.",
)
@click.option(
    "--by-month",
    "by_month",
    is_flag=True,
    help="Count the lapses per calendar month instead of listing every charge.",
)
@click.option(
    "--by-quarter",
    "by_quarter",
    is_flag=True,
    help="Count the lapses per calendar quarter instead of listing every charge.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_insurance_expiry(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property_flag: bool,
    by_tenant_flag: bool,
    by_month: bool,
    by_quarter: bool,
    by_band_flag: bool,
    by_code_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Which insurance charges stop in the window, and what those leases still owe."""
    service = InsuranceExpiryService(app.database, app.audit)
    rows = service.expiring(
        as_of=app.day_of(as_of),
        from_date=from_date.date(),
        to_date=to_date.date(),
        property_code=property_code,
    )
    if by_code_flag:
        codes = by_code(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, insurance_by_code_csv(codes), unit="codes")
        body = table(
            ["code", "charges", "a period", "owed"],
            [
                [
                    item.charge_code,
                    str(item.charges),
                    money_column(item.amount_cents),
                    money_column(item.outstanding_cents),
                ]
                for item in codes
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, codes, body or "no insurance lapses in this window"
        )
    if by_band_flag:
        bands = by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, insurance_by_band_csv(bands), unit="bands")
        body = table(
            ["band", "charges", "a period", "owed"],
            [
                [
                    item.band,
                    str(item.charges),
                    money_column(item.amount_cents),
                    money_column(item.outstanding_cents),
                ]
                for item in bands
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "band": item.band,
                    "charges": item.charges,
                    "amount_cents": item.amount_cents,
                    "outstanding_cents": item.outstanding_cents,
                }
                for item in bands
            ],
            body or "no insurance lapses in this window",
        )
    if by_month or by_quarter:
        periods = by_period(rows, months_per_period=1 if by_month else 3)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, insurance_by_period_csv(periods), unit="periods"
            )
        body = table(
            ["period", "charges", "a period", "owed"],
            [
                [
                    item.period,
                    str(item.charges),
                    money_column(item.amount_cents),
                    money_column(item.outstanding_cents),
                ]
                for item in periods
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "period": item.period,
                    "charges": item.charges,
                    "amount_cents": item.amount_cents,
                    "outstanding_cents": item.outstanding_cents,
                }
                for item in periods
            ],
            body or "no insurance charge lapses in this window",
        )
    if by_tenant_flag:
        tenants = by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, insurance_by_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "charges", "a period", "owed", "soonest"],
            [
                [
                    item.tenant,
                    str(item.charges),
                    money_column(item.amount_cents),
                    money_column(item.outstanding_cents),
                    f"{item.soonest_days_left} d",
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "tenant": item.tenant,
                    "charges": item.charges,
                    "amount_cents": item.amount_cents,
                    "outstanding_cents": item.outstanding_cents,
                    "soonest_days_left": item.soonest_days_left,
                }
                for item in tenants
            ],
            body or "no insurance charge lapses in this window",
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, insurance_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "charges", "a period", "owed", "soonest"],
            [
                [
                    item.property_code,
                    str(item.charges),
                    money_column(item.amount_cents),
                    money_column(item.outstanding_cents),
                    f"{item.soonest_days_left} d",
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "charges": item.charges,
                    "amount_cents": item.amount_cents,
                    "outstanding_cents": item.outstanding_cents,
                    "soonest_days_left": item.soonest_days_left,
                }
                for item in totals
            ],
            body or "no insurance charge lapses in this window",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, insurance_expiry_csv(rows), unit="charges")
    charged, owed, soon = service.totals(rows)
    body = table(
        ["ends", "days left", "lease", "tenant", "property", "charge", "amount", "owed"],
        [
            [
                row.ends_on.isoformat(),
                str(row.days_left),
                row.lease_code,
                row.tenant,
                row.property_code,
                row.charge_code,
                money_column(row.amount_cents),
                money_column(row.outstanding_cents),
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(
            body,
            f"{len(rows)} charge(s)  {money_column(charged)} a period"
            f"  {money_column(owed)} owed behind them  {soon} lapse within a month",
        )
    payload = {
        "charges": [
            {
                **asdict(row),
                "lapses_soon": row.lapses_soon,
                "uncovered_cents": row.uncovered_cents,
            }
            for row in rows
        ],
        "outstanding_cents": owed,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "no insurance charge ends here")


GROUPS = ()
