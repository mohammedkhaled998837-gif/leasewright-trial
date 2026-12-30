"""What the open invoices are expected to bring in, week by week."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import cash_forecast_csv, forecast_by_month_csv
from leasewright.service.cash_forecast import DEFAULT_WEEKS, CashForecastService, by_month


@report_group.command("cash-forecast")
@AS_OF_OPTION
@click.option(
    "--weeks",
    default=DEFAULT_WEEKS,
    show_default=True,
    type=click.IntRange(min=1, max=104),
    help="How many weeks of receipts to state.",
)
@PROPERTY_OPTION
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the forecast up per month instead of listing every week.",
)
@csv_option("Write the same weeks to a spreadsheet instead of printing them.")
@pass_app
def report_cash_forecast(
    app: AppContext,
    as_of: datetime | None,
    weeks: int,
    property_code: str | None,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What is due to arrive each week, with the money already overdue in the first one."""
    service = CashForecastService(app.database, app.audit)
    target = app.day_of(as_of)
    rows, beyond = service.weeks(as_of=target, weeks=weeks, property_code=property_code)
    if by_month_flag:
        months = by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, forecast_by_month_csv(months), unit="months")
        body = table(
            ["month", "invoices", "due", "overdue", "total"],
            [
                [
                    item.month,
                    str(item.invoices),
                    money_column(item.due_cents),
                    money_column(item.overdue_cents),
                    money_column(item.total_cents),
                ]
                for item in months
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "month": item.month,
                    "invoices": item.invoices,
                    "due_cents": item.due_cents,
                    "overdue_cents": item.overdue_cents,
                    "total_cents": item.total_cents,
                }
                for item in months
            ],
            body or "nothing is expected in this window",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cash_forecast_csv(rows), unit="weeks")
    totals = service.totals(rows, beyond)
    body = table(
        ["week of", "to", "invoices", "due", "overdue", "total"],
        [
            [
                row.week_start.isoformat(),
                row.week_end.isoformat(),
                str(row.invoices),
                money_column(row.due_cents),
                money_column(row.overdue_cents),
                money_column(row.total_cents),
            ]
            for row in rows
        ],
    )
    if totals.expected_cents or totals.beyond_cents:
        body = section(
            body,
            f"expected {money_column(totals.expected_cents)}"
            f"  of it overdue {money_column(totals.overdue_cents)}"
            f"  past the window {money_column(totals.beyond_cents)}",
        )
    payload = {
        "weeks": [asdict(row) | {"total_cents": row.total_cents} for row in rows],
        "expected_cents": totals.expected_cents,
        "overdue_cents": totals.overdue_cents,
        "beyond_cents": totals.beyond_cents,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "nothing is due to arrive")


GROUPS = ()
