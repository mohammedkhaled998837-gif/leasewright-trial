"""Bad debt: what was written off, why, and what came back.

A write-off is the office saying the money will not come, so it is read on its own: by tenant, by
property, by reason and by month, with the recoveries that followed it.
"""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, table
from leasewright.cli.report_cmd import DAY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    bad_debt_by_property_csv,
    bad_debt_by_reason_csv,
    bad_debt_by_tenant_csv,
    bad_debt_csv,
    bad_debt_month_csv,
)
from leasewright.service.reports import ReportService
from leasewright.service.write_off import WriteOffService


@report_group.command("bad-debt")
@click.option("--from", "period_start", required=True, type=DAY_OPTION)
@click.option("--to", "period_end", required=True, type=DAY_OPTION)
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the window's loss up per property instead of listing every movement.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the window's loss up per tenant instead of listing every movement.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the window's loss up per month it was written off in.",
)
@click.option(
    "--by-reason",
    "by_reason_flag",
    is_flag=True,
    help="Add the window's loss up per stated reason instead of listing every movement.",
)
@csv_option("Write the movements to a spreadsheet instead of the terminal.")
@pass_app
def report_bad_debt(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    period_start: datetime,
    period_end: datetime,
    by_property_flag: bool,
    by_tenant_flag: bool,
    by_reason_flag: bool,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What was written off and recovered in a window, and why."""

    if by_month_flag:
        months = WriteOffService(app.database, app.audit).by_month(
            start=period_start.date(), end=period_end.date()
        )
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, bad_debt_month_csv(months), unit="months")
        body = table(
            ["month", "movements", "written off", "recovered"],
            [
                [
                    item.period,
                    str(item.movements),
                    money_column(item.written_off_cents),
                    money_column(item.recovered_cents),
                ]
                for item in months
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "period": item.period,
                    "movements": item.movements,
                    "written_off_cents": item.written_off_cents,
                    "recovered_cents": item.recovered_cents,
                }
                for item in months
            ],
            body or "nothing was written off in that window",
        )
    if by_reason_flag:
        reasons = WriteOffService(app.database, app.audit).by_reason(
            start=period_start.date(), end=period_end.date()
        )
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, bad_debt_by_reason_csv(reasons), unit="reasons"
            )
        body = table(
            ["reason", "movements", "written off", "recovered"],
            [
                [
                    item.reason,
                    str(item.movements),
                    money_column(item.written_off_cents),
                    money_column(item.recovered_cents),
                ]
                for item in reasons
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "reason": item.reason,
                    "movements": item.movements,
                    "written_off_cents": item.written_off_cents,
                    "recovered_cents": item.recovered_cents,
                }
                for item in reasons
            ],
            body or "nothing was written off in that window",
        )
    if by_tenant_flag:
        tenants = WriteOffService(app.database, app.audit).by_tenant(
            start=period_start.date(), end=period_end.date()
        )
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, bad_debt_by_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "movements", "written off", "recovered", "net"],
            [
                [
                    item.tenant,
                    str(item.movements),
                    money_column(item.written_off_cents),
                    money_column(item.recovered_cents),
                    money_column(item.net_cents),
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "tenant": item.tenant,
                    "movements": item.movements,
                    "written_off_cents": item.written_off_cents,
                    "recovered_cents": item.recovered_cents,
                    "net_cents": item.net_cents,
                }
                for item in tenants
            ],
            body or "nothing was written off in that window",
        )

    if by_property_flag:
        properties = WriteOffService(app.database, app.audit).by_property(
            start=period_start.date(), end=period_end.date()
        )
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, bad_debt_by_property_csv(properties), unit="properties"
            )
        body = table(
            ["property", "movements", "written off", "recovered", "net"],
            [
                [
                    item.property_code,
                    str(item.movements),
                    money_column(item.written_off_cents),
                    money_column(item.recovered_cents),
                    money_column(item.net_cents),
                ]
                for item in properties
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "movements": item.movements,
                    "written_off_cents": item.written_off_cents,
                    "recovered_cents": item.recovered_cents,
                    "net_cents": item.net_cents,
                }
                for item in properties
            ],
            body or "nothing was written off in that window",
        )
    report = ReportService(app.database, app.audit).bad_debt(
        start=period_start.date(), end=period_end.date()
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, bad_debt_csv(report), unit="movements")
    rows = report.rows
    text = table(
        ["invoice", "lease", "tenant", "movement", "amount", "on", "reason"],
        [
            [
                row.invoice_number,
                row.lease_code,
                row.tenant,
                row.kind,
                money_column(row.amount_cents),
                row.occurred_on.isoformat(),
                row.reason,
            ]
            for row in rows
        ],
    )
    text += (
        f"\nwritten off: {money_column(report.written_off_cents)}"
        f"\nrecovered: {money_column(report.recovered_cents)}"
        f"\nnet loss: {money_column(report.net_cents)}"
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {
            "rows": rows,
            "written_off_cents": report.written_off_cents,
            "recovered_cents": report.recovered_cents,
            "net_cents": report.net_cents,
        },
        text if rows else "nothing written off in that window",
    )
