"""The tenant statement: what one tenant was billed, paid and credited."""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.calendar_math import Period
from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_section
from leasewright.cli.options import AS_OF_OPTION, LEASE_REQUIRED_OPTION, csv_option
from leasewright.cli.render import choose, money_column
from leasewright.cli.report_cmd import (
    period_options,
    report_group,
    write_sheet_answer,
)
from leasewright.cli.statement_view import statement_text
from leasewright.io.exports import (
    statement_csv,
    tenant_ledger_by_bucket_csv,
    tenant_ledger_by_month_csv,
    tenant_ledger_csv,
)
from leasewright.service.statements import StatementService
from leasewright.service.tenant_ledger import TenantLedgerService
from leasewright.service.tenant_ledger import by_month as ledger_by_month


@report_group.command("tenant-statement")
@LEASE_REQUIRED_OPTION
@period_options
@csv_option("Write the movements to a spreadsheet instead of printing them.")
@pass_app
def report_tenant_statement(
    app: AppContext,
    lease_code: str,
    period_start: datetime,
    period_end: datetime,
    csv_path: str | None,
) -> tuple[int, str]:
    """What one tenant was billed, paid and credited, with a running balance."""
    statement = StatementService(app.database, app.audit).build(
        lease_code=lease_code, period=Period(period_start.date(), period_end.date())
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, statement_csv(statement), unit="movements")
    return EXIT_ANSWERED, choose(app.json_mode, statement, statement_text(statement))


@report_group.command("tenant-ledger")
@LEASE_REQUIRED_OPTION
@AS_OF_OPTION
@click.option(
    "--min-days",
    default=0,
    show_default=True,
    type=click.IntRange(min=0),
    help="Only invoices this many days late or more.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Add the open invoices up per month they billed instead of listing every invoice.",
)
@click.option(
    "--by-bucket",
    "by_bucket_flag",
    is_flag=True,
    help="Add the open invoices up by age bucket instead of listing every invoice.",
)
@csv_option("Write the ledger to a spreadsheet instead of printing it.")
@pass_app
def report_tenant_ledger(
    app: AppContext,
    lease_code: str,
    as_of: datetime | None,
    min_days: int,
    by_bucket_flag: bool,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """One tenant's open invoices with their age and the last reminder sent."""
    target = app.day_of(as_of)
    lease = app.lease(lease_code)
    service = TenantLedgerService(app.database, app.audit)
    rows = service.ledger(lease_id=lease.id, as_of=target, min_days_late=min_days)
    if by_month_flag:
        months = ledger_by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, tenant_ledger_by_month_csv(months), unit="months"
            )
        return answer_section(
            app,
            ["month", "invoices", "owed"],
            [
                [item.month, str(item.invoices), money_column(item.outstanding_cents)]
                for item in months
            ],
            payload={"lease": lease.code, "months": months},
            footer=f"owed  {money_column(sum(item.outstanding_cents for item in months))}",
            empty="nothing open on this lease",
        )
    if by_bucket_flag:
        buckets = service.by_bucket(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, tenant_ledger_by_bucket_csv(buckets), unit="buckets"
            )
        return answer_section(
            app,
            ["bucket", "invoices", "owed", "worst days"],
            [
                [
                    item.bucket,
                    str(item.invoices),
                    money_column(item.outstanding_cents),
                    str(item.worst_days),
                ]
                for item in buckets
            ],
            payload={"lease": lease.code, "buckets": buckets},
            footer=f"owed  {money_column(sum(item.outstanding_cents for item in buckets))}",
            empty="nothing open on this lease",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, tenant_ledger_csv(rows), unit="invoices")
    owed = sum(row.outstanding_cents for row in rows)
    return answer_section(
        app,
        ["invoice", "period", "due", "days", "bucket", "total", "paid", "owed", "reminder"],
        [
            [
                row.number,
                f"{row.period_start} to {row.period_end}",
                row.due_date.isoformat(),
                str(row.days_late),
                row.bucket,
                money_column(row.total_cents),
                money_column(row.paid_cents),
                money_column(row.outstanding_cents),
                "none"
                if row.last_reminder is None
                else f"level {row.last_level} on {row.last_reminder.isoformat()}",
            ]
            for row in rows
        ],
        payload={"lease": lease.code, "rows": rows, "owed_cents": owed},
        footer=f"owed  {money_column(owed)}",
        empty="nothing open on this lease",
    )
