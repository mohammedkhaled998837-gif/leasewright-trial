"""The recurring charges in force across the portfolio, priced a month at a time."""

from __future__ import annotations

from dataclasses import asdict

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    charge_register_csv,
    charge_register_frequency_csv,
    charge_register_month_csv,
    charge_register_property_csv,
)
from leasewright.service.charge_register import ChargeRegisterService, by_month


@report_group.command("charge-register")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option("--by-code", is_flag=True, help="Add the charges by code instead of listing them.")
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the charges up by the month they started instead of listing them.",
)
@click.option(
    "--by-frequency",
    "by_frequency",
    is_flag=True,
    help="Add the charges up per billing frequency instead of listing them.",
)
@click.option(
    "--by-property",
    "by_property",
    is_flag=True,
    help="Add the charges by property instead of listing them.",
)
@csv_option("Write the same charges to a spreadsheet instead of printing them.")
@pass_app
def report_charge_register(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: object,
    property_code: str | None,
    by_code: bool,
    by_frequency: bool,
    by_month_flag: bool,
    by_property: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Every recurring charge in force, on a monthly footing, or the same money by code."""
    if by_code and by_property:
        raise click.UsageError("--by-code and --by-property answer two different questions")
    service = ChargeRegisterService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), property_code=property_code)  # type: ignore[arg-type]
    count, monthly, open_ended = service.totals(rows)
    if by_month_flag:
        months = by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, charge_register_month_csv(months), unit="months"
            )
        body = table(
            ["month", "charges", "leases", "a month"],
            [
                [item.month, str(item.charges), str(item.leases), money_column(item.monthly_cents)]
                for item in months
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, months, body or "no charge is in force")
    if by_frequency:
        frequencies = service.by_frequency(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, charge_register_frequency_csv(frequencies), unit="frequencies"
            )
        body = table(
            ["frequency", "charges", "leases", "a month"],
            [
                [
                    item.frequency,
                    str(item.charges),
                    str(item.leases),
                    money_column(item.monthly_cents),
                ]
                for item in frequencies
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, frequencies, body or "no charge is in force")
    if by_property:
        properties = service.by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, charge_register_property_csv(properties), unit="properties"
            )
        body = table(
            ["property", "charges", "leases", "open ended", "a month"],
            [
                [
                    total.property_code,
                    str(total.charges),
                    str(total.leases),
                    str(total.open_ended),
                    money_column(total.monthly_cents),
                ]
                for total in properties
            ],
        )
        if properties:
            body = section(body, f"{len(properties)} propert(ies)  {money_column(monthly)} a month")
        return EXIT_ANSWERED, choose(
            app.json_mode,
            {"properties": [asdict(total) for total in properties], "monthly_cents": monthly},
            body or "no charge is in force on that date",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, charge_register_csv(rows), unit="charges")
    if by_code:
        totals = service.by_code(rows)
        body = table(
            ["code", "charges", "leases", "a month"],
            [
                [
                    total.charge_code,
                    str(total.charges),
                    str(total.leases),
                    money_column(total.monthly_cents),
                ]
                for total in totals
            ],
        )
        if totals:
            body = section(body, f"{len(totals)} code(s)  {money_column(monthly)} a month")
        return EXIT_ANSWERED, choose(
            app.json_mode,
            {"codes": [asdict(total) for total in totals], "monthly_cents": monthly},
            body or "no charge is in force on that date",
        )
    body = table(
        ["code", "lease", "tenant", "property", "frequency", "amount", "a month", "to"],
        [
            [
                row.charge_code,
                row.lease_code,
                row.tenant,
                row.property_code,
                row.frequency,
                money_column(row.amount_cents),
                money_column(row.monthly_cents),
                row.end_date.isoformat() if row.end_date else "open",
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(
            body,
            f"{count} charge(s)  {money_column(monthly)} a month  {open_ended} run open ended",
        )
    payload = {
        "charges": [
            {**asdict(row), "is_open_ended": row.is_open_ended, "is_one_off": row.is_one_off}
            for row in rows
        ],
        "monthly_cents": monthly,
    }
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, body or "no charge is in force on that date"
    )


GROUPS = ()
