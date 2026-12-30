"""One line per invoice line, for the ledger an accountant posts into.

Its own module rather than another command on `report_money_cmd`, which already carries the arrears
and the ageing.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    ledger_accounts_csv,
    ledger_csv,
    postings_by_month_csv,
    postings_by_property_csv,
    postings_by_status_csv,
    postings_by_tenant_csv,
)
from leasewright.service.ledger import (
    LedgerService,
    by_month,
    by_property,
    by_status,
    by_tenant,
)

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("ledger")
@click.option("--from", "from_date", required=True, type=DAY, help="First period start.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last period start.")
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="State the window per property instead of line by line.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="State the window per tenant instead of line by line.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="State the window per month it was issued in instead of line by line.",
)
@click.option(
    "--by-status",
    "by_status_flag",
    is_flag=True,
    help="State the window per invoice status instead of line by line.",
)
@click.option(
    "--by-account",
    "by_account",
    is_flag=True,
    help="State the window per account instead of line by line.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_ledger(  # noqa: PLR0911, PLR0912 - one return per output shape, six shapes
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property_flag: bool,
    by_tenant_flag: bool,
    by_month_flag: bool,
    by_status_flag: bool,
    by_account: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Every invoice line in the window, or the same money stated per account."""
    service = LedgerService(app.database, app.audit)
    rows = service.rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    totals = service.totals(rows)
    if by_month_flag:
        months = by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, postings_by_month_csv(months), unit="months")
        body = table(
            ["month", "lines", "amount"],
            [[item.month, str(item.lines), money_column(item.amount_cents)] for item in months],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {"month": item.month, "lines": item.lines, "amount_cents": item.amount_cents}
                for item in months
            ],
            body or "nothing was billed in this window",
        )
    if by_status_flag:
        statuses = by_status(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, postings_by_status_csv(statuses), unit="statuses"
            )
        body = table(
            ["status", "lines", "amount"],
            [[item.status, str(item.lines), money_column(item.amount_cents)] for item in statuses],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {"status": item.status, "lines": item.lines, "amount_cents": item.amount_cents}
                for item in statuses
            ],
            body or "nothing was billed in this window",
        )
    if by_tenant_flag:
        tenants = by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, postings_by_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "lines", "amount"],
            [[item.tenant, str(item.lines), money_column(item.amount_cents)] for item in tenants],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {"tenant": item.tenant, "lines": item.lines, "amount_cents": item.amount_cents}
                for item in tenants
            ],
            body or "nothing was billed in this window",
        )
    if by_property_flag:
        properties = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, postings_by_property_csv(properties), unit="properties"
            )
        body = table(
            ["property", "lines", "amount"],
            [
                [item.property_code, str(item.lines), money_column(item.amount_cents)]
                for item in properties
            ],
        )
        billed = sum(item.amount_cents for item in properties)
        if properties:
            body = section(body, f"{len(properties)} propert(ies) for {money_column(billed)}")
        return EXIT_ANSWERED, choose(
            app.json_mode,
            {
                "properties": [
                    {
                        "property_code": item.property_code,
                        "lines": item.lines,
                        "amount_cents": item.amount_cents,
                    }
                    for item in properties
                ],
                "amount_cents": billed,
            },
            body or "nothing was billed in this window",
        )
    if by_account:
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, ledger_accounts_csv(totals), unit="accounts")
        body = table(
            ["account", "lines", "amount", "taxable", "exempt"],
            [
                [
                    total.charge_code,
                    str(total.lines),
                    money_column(total.amount_cents),
                    money_column(total.taxable_cents),
                    money_column(total.exempt_cents),
                ]
                for total in totals
            ],
        )
        billed = sum(total.amount_cents for total in totals)
        answer = section(body, f"{len(totals)} account(s) for {money_column(billed)}")
        return EXIT_ANSWERED, choose(
            app.json_mode,
            {
                "accounts": [
                    {**asdict(total), "exempt_cents": total.exempt_cents} for total in totals
                ],
                "amount_cents": billed,
            },
            answer,
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, ledger_csv(rows), unit="lines")
    body = table(
        ["issued", "invoice", "lease", "tenant", "code", "description", "amount"],
        [
            [
                row.issue_date.isoformat(),
                row.invoice_number,
                row.lease_code,
                row.tenant,
                row.charge_code,
                row.description,
                money_column(row.amount_cents),
            ]
            for row in rows
        ],
    )
    if totals:
        closing = ", ".join(
            f"{total.charge_code} {money_column(total.amount_cents)}" for total in totals
        )
        body = section(body, closing)
    payload = {"rows": [asdict(row) for row in rows], "totals": [asdict(t) for t in totals]}
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, body or "nothing was billed in this window"
    )


GROUPS = ()
