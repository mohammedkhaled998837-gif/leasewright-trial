"""Owner-facing money reports: what was billed, collected, owed and lost.

The portfolio reports - rent roll, occupancy, expiring terms - stay in :mod:`report_cmd`. These
answer what the owner is paid and what the tenant still owes, which is a different reader with a
different question: the portfolio reports describe the space, and these describe the money. The
split is by subject, so a change to how a bill is taxed does not open the file that lists units.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.calendar_math import Period
from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, key_values, money_column, section, table
from leasewright.cli.report_cmd import (
    DAY_OPTION,
    PROPERTY_OPTION,
    period_options,
    report_group,
    write_sheet_answer,
)
from leasewright.io.exports import (
    cash_position_csv,
    income_by_kind_csv,
    income_csv,
    owner_statement_csv,
    tax_by_period_csv,
    tax_by_property_csv,
    tax_code_csv,
    tax_summary_csv,
)
from leasewright.service.cash_position import CashPositionService
from leasewright.service.income import IncomeService
from leasewright.service.owner_statement import OwnerStatementService
from leasewright.service.tax_summary import TaxSummaryService, by_period, by_property


@report_group.command("tax-summary")
@period_options
@PROPERTY_OPTION
@click.option(
    "--by-code",
    "by_code",
    is_flag=True,
    help="Cut the window by charge code instead of by month and property.",
)
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the window's tax up per property instead of month by month.",
)
@click.option(
    "--by-month",
    "by_month",
    is_flag=True,
    help="Add the tax up per calendar month instead of per tax code.",
)
@click.option(
    "--by-quarter",
    "by_quarter",
    is_flag=True,
    help="Add the window's tax up per calendar quarter instead of month by month.",
)
@click.option(
    "--by-year",
    "by_year",
    is_flag=True,
    help="Add the window's tax up per calendar year instead of month by month.",
)
@csv_option("Write the same summary to a spreadsheet instead of printing it.")
@pass_app
def report_tax_summary(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    period_start: datetime,
    period_end: datetime,
    property_code: str | None,
    by_code: bool,
    by_property_flag: bool,
    by_month: bool,
    by_quarter: bool,
    by_year: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Tax charged per month and per property, from the invoices that charged it."""
    window = {"period_start": period_start.date(), "period_end": period_end.date()}
    if by_code:
        service = TaxSummaryService(app.database, app.audit)
        codes = service.by_code(**window, property_code=property_code)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, tax_code_csv(codes), unit="codes")
        taxable = sum(row.taxable_cents for row in codes)
        exempt = sum(row.exempt_cents for row in codes)
        body = table(
            ["code", "name", "lines", "taxable", "exempt", "billed"],
            [
                [
                    row.charge_code,
                    row.charge_name,
                    str(row.lines),
                    money_column(row.taxable_cents),
                    money_column(row.exempt_cents),
                    money_column(row.billed_cents),
                ]
                for row in codes
            ],
        )
        if codes:
            body = section(
                body,
                f"taxable {money_column(taxable)}  exempt {money_column(exempt)}",
            )
        payload = {
            "codes": [{**asdict(row), "billed_cents": row.billed_cents} for row in codes],
            "taxable_cents": taxable,
            "exempt_cents": exempt,
        }
        return EXIT_ANSWERED, choose(
            app.json_mode, payload, body or "nothing billed in that window"
        )
    rows = TaxSummaryService(app.database, app.audit).summary(**window, property_code=property_code)
    if by_month or by_quarter or by_year:
        per_period = 1 if by_month else 3 if by_quarter else 12
        periods = by_period(rows, months_per_period=per_period)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, tax_by_period_csv(periods), unit="periods")
        body = table(
            ["period", "months", "invoices", "taxable", "tax", "rate"],
            [
                [
                    item.period,
                    str(item.months),
                    str(item.invoices),
                    money_column(item.taxable_cents),
                    money_column(item.tax_cents),
                    f"{item.rate_bp / 100:.2f}%",
                ]
                for item in periods
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "period": item.period,
                    "months": item.months,
                    "invoices": item.invoices,
                    "taxable_cents": item.taxable_cents,
                    "tax_cents": item.tax_cents,
                    "rate_bp": item.rate_bp,
                }
                for item in periods
            ],
            body or "nothing billed in that window",
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, tax_by_property_csv(totals), unit="properties")
        body = table(
            ["property", "months", "invoices", "taxable", "tax", "rate"],
            [
                [
                    item.property_code,
                    str(item.months),
                    str(item.invoices),
                    money_column(item.taxable_cents),
                    money_column(item.tax_cents),
                    f"{item.rate_bp / 100:.2f}%",
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "months": item.months,
                    "invoices": item.invoices,
                    "taxable_cents": item.taxable_cents,
                    "tax_cents": item.tax_cents,
                    "total_cents": item.total_cents,
                    "rate_bp": item.rate_bp,
                }
                for item in totals
            ],
            body or "nothing billed in that window",
        )
    if csv_path is not None:
        text = tax_summary_csv(app.database, app.audit, **window, property_code=property_code)
        return write_sheet_answer(app, csv_path, text, unit="rows")
    text = table(
        ["month", "property", "invoices", "taxable", "tax", "rate", "total"],
        [
            [
                row.month,
                row.property_code,
                str(row.invoices),
                money_column(row.taxable_cents),
                money_column(row.tax_cents),
                f"{row.rate_bp / 100:.2f}%",
                money_column(row.total_cents),
            ]
            for row in rows
        ],
    )
    return EXIT_ANSWERED, choose(app.json_mode, rows, text or "nothing billed in that window")


@report_group.command("income")
@click.option("--from", "start", required=True, type=DAY_OPTION, help="First period start.")
@click.option("--to", "end", required=True, type=DAY_OPTION, help="Last period start.")
@PROPERTY_OPTION
@click.option("--monthly", is_flag=True, help="Also break the total down by month.")
@click.option(
    "--by-kind",
    "by_kind_flag",
    is_flag=True,
    help="Add the income up per kind of charge instead of per charge code.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_income(
    app: AppContext,
    start: datetime,
    end: datetime,
    property_code: str | None,
    monthly: bool,
    by_kind_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Income by charge code for the periods that start inside a window."""

    service = IncomeService(app.database, app.audit)
    rows = service.by_charge_code(
        period_start=start.date(), period_end=end.date(), property_code=property_code
    )
    if by_kind_flag:
        kinds = service.by_kind(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, income_by_kind_csv(kinds), unit="kinds")
        body = table(
            ["kind", "codes", "lines", "taxable", "exempt", "total"],
            [
                [
                    item.kind,
                    str(item.codes),
                    str(item.lines),
                    money_column(item.taxable_cents),
                    money_column(item.exempt_cents),
                    money_column(item.taxable_cents + item.exempt_cents),
                ]
                for item in kinds
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, kinds, body or "nothing billed")
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, income_csv(rows), unit="charge codes")
    text = table(
        ["code", "name", "kind", "lines", "taxable", "exempt", "total"],
        [
            [
                row.charge_code,
                row.name,
                row.kind,
                str(row.line_count),
                money_column(row.taxable_cents),
                money_column(row.exempt_cents),
                money_column(row.total_cents),
            ]
            for row in rows
        ],
    )
    if not rows:
        return EXIT_ANSWERED, choose(app.json_mode, {"rows": [], "months": []}, "nothing billed")
    total = sum(row.total_cents for row in rows)
    text += "\n\n" + f"total {money_column(total)}"
    months: list[tuple[str, int]] = []
    if monthly:
        months = service.monthly(
            period_start=start.date(), period_end=end.date(), property_code=property_code
        )
        text += "\n\n" + table(
            ["month", "billed"], [[month, money_column(amount)] for month, amount in months]
        )
    return EXIT_ANSWERED, choose(app.json_mode, {"rows": rows, "months": months}, text)


@report_group.command("cash")
@click.option("--property", "property_code", required=True)
@period_options
@csv_option("Write the same position to a single-row spreadsheet.")
@pass_app
def report_cash(
    app: AppContext,
    property_code: str,
    period_start: datetime,
    period_end: datetime,
    csv_path: str | None,
) -> tuple[int, str]:
    """Where one property stands for a period: in, out, owed and held."""
    position = CashPositionService(app.database, app.audit).build(
        property_code=property_code,
        period=Period(period_start.date(), period_end.date()),
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cash_position_csv(position), unit="properties")
    text = key_values(
        [
            ("property", position.property_code),
            ("period", f"{position.period_start} to {position.period_end}"),
            ("billed", money_column(position.billed_cents)),
            ("credited", money_column(position.credited_cents)),
            ("net billed", money_column(position.net_billed_cents)),
            ("collected", money_column(position.collected_cents)),
            ("refunded", money_column(position.refunded_cents)),
            ("net tax", money_column(position.tax_cents)),
            ("still uncollected (including tax)", money_column(position.uncollected_cents)),
            ("paid to the owner", money_column(position.distributed_cents)),
            ("still undistributed", money_column(position.undistributed_cents)),
            ("deposits held", money_column(position.deposits_held_cents)),
            ("arrears to date", money_column(position.arrears_cents)),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, position, text)


@report_group.command("owner-statement")
@click.option("--property", "property_code", required=True)
@period_options
@csv_option("Write the statement as a spreadsheet instead of printing it.")
@pass_app
def report_owner_statement(
    app: AppContext,
    property_code: str,
    period_start: datetime,
    period_end: datetime,
    csv_path: str | None,
) -> tuple[int, str]:
    """What one property billed, collected and is still owed for a period."""

    statement = OwnerStatementService(app.database, app.audit).build(
        property_code=property_code,
        period_start=period_start.date(),
        period_end=period_end.date(),
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, owner_statement_csv(statement), unit="lines")
    head = key_values(
        [
            ("property", statement.property_code),
            ("period", f"{statement.period_start} to {statement.period_end}"),
            ("leases billed", str(statement.leases_billed)),
            ("billed", money_column(statement.billed_cents)),
            ("credited", money_column(statement.credited_cents)),
            ("written off", money_column(statement.written_off_cents)),
            ("collected", money_column(statement.collected_cents)),
            ("net tax", money_column(statement.tax_cents)),
            (
                "still uncollected this period (including tax)",
                money_column(statement.uncollected_cents),
            ),
            ("arrears to date", money_column(statement.arrears_cents)),
            ("deposits held", money_column(statement.deposits_held_cents)),
            ("paid to the owner", money_column(statement.distributed_cents)),
            ("still undistributed", money_column(statement.undistributed_cents)),
        ]
    )
    detail = table(
        ["charge code", "name", "billed"],
        [
            [line.charge_code, line.name, money_column(line.billed_cents)]
            for line in statement.lines
        ],
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {**asdict(statement), "uncollected_cents": statement.uncollected_cents},
        section(head, detail or "nothing billed in this period"),
    )
