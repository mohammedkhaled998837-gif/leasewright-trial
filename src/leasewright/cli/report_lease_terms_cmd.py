"""The lease-term reports: options coming due, concessions running, deposits held."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, table
from leasewright.cli.report_cmd import (
    DAY_OPTION,
    PROPERTY_OPTION,
    report_group,
    write_sheet_answer,
)
from leasewright.io.exports import (
    concession_totals_csv,
    concessions_csv,
    deposits_csv,
    option_due_csv,
    option_groups_csv,
    totals_csv,
)
from leasewright.service.portfolio_reports import (
    PortfolioReportService,
    concessions_by,
)
from leasewright.service.renewal_pipeline import RenewalPipelineService
from leasewright.service.renewal_pipeline import group_by as option_groups
from leasewright.service.totals import sum_by


@report_group.command("options-expiring")
@click.option("--as-of", "as_of", default=None, type=DAY_OPTION, help="Defaults to today.")
@click.option("--within-days", default=90, show_default=True, type=click.IntRange(min=0))
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Count the due options per property instead of listing every option.",
)
@click.option(
    "--by-tenant",
    "by_tenant",
    is_flag=True,
    help="Count the due options per tenant instead of listing every option.",
)
@click.option(
    "--by-kind",
    "by_kind",
    is_flag=True,
    help="Count the due options by kind instead of listing every option.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_options_expiring(
    app: AppContext,
    as_of: datetime | None,
    within_days: int,
    by_property_flag: bool,
    by_tenant: bool,
    by_kind: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Open options whose notice deadline falls inside the horizon."""

    target = app.day_of(as_of)
    if by_property_flag or by_kind or by_tenant:
        due = RenewalPipelineService(app.database, app.audit).due(
            as_of=target, within_days=within_days
        )
        if by_kind:
            group_key = "kind"
        elif by_tenant:
            group_key = "tenant"
        else:
            group_key = "property_code"
        grouped = option_groups(due, key=group_key)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, option_groups_csv(grouped), unit="groups")
        header = "kind" if by_kind else "tenant" if by_tenant else "property"
        body = table(
            [header, "options", "soonest"],
            [[item.key, str(item.options), f"{item.soonest_days_left} d"] for item in grouped],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    header: item.key,
                    "options": item.options,
                    "soonest_days_left": item.soonest_days_left,
                }
                for item in grouped
            ],
            body or "nothing expiring",
        )
    found = RenewalPipelineService(app.database, app.audit).due(
        as_of=target, within_days=within_days
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, option_due_csv(found), unit="options")
    text = table(
        ["lease", "tenant", "property", "kind", "decide by", "days left"],
        [
            [
                item.lease_code,
                item.tenant,
                item.property_code,
                item.kind,
                item.decide_by.isoformat(),
                str(item.days_left),
            ]
            for item in found
        ],
    )
    return EXIT_ANSWERED, choose(app.json_mode, found, text or "nothing expiring")


@report_group.command("concessions")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the concessions up per property instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the concessions up per tenant instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_concessions(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    by_property_flag: bool,
    by_tenant_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Free rent and other concessions still running on the portfolio."""

    target = app.day_of(as_of)
    if by_property_flag or by_tenant_flag:
        concession_rows = PortfolioReportService(app.database, app.audit).concessions(
            as_of=target, property_code=property_code
        )
        grouped = concessions_by(
            concession_rows, key="tenant" if by_tenant_flag else "property_code"
        )
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, concession_totals_csv(grouped), unit="parties")
        header = "tenant" if by_tenant_flag else "property"
        body = table(
            [header, "leases", "days", "given away"],
            [
                [item.key, str(item.rows), str(item.days), money_column(item.given_cents)]
                for item in grouped
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    header: item.key,
                    "leases": item.rows,
                    "days": item.days,
                    "given_cents": item.given_cents,
                }
                for item in grouped
            ],
            body or "no concession is running",
        )
    rows = PortfolioReportService(app.database, app.audit).concessions(
        as_of=target, property_code=property_code
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, concessions_csv(rows), unit="concessions")
    text = table(
        ["lease", "tenant", "from", "to", "days", "percent", "reason", "given away"],
        [
            [
                row.lease_code,
                row.tenant,
                row.start_date.isoformat(),
                row.end_date.isoformat(),
                str(row.days),
                f"{row.percent_bp / 100:.2f}",
                row.reason,
                money_column(row.value_cents),
            ]
            for row in rows
        ],
    )
    given_away = sum(row.value_cents for row in rows)
    if rows:
        text += "\n\n" + f"given away {money_column(given_away)}"
    payload = {
        "concessions": [
            {**asdict(row), "days": row.days, "value_cents": row.value_cents} for row in rows
        ],
        "given_away_cents": given_away,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, text or "no concessions running")


@report_group.command("deposits")
@click.option("--lease", "lease_code", default=None, help="Only this lease's deposit.")
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the deposits up per property instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the deposits up per tenant instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposits(
    app: AppContext,
    lease_code: str | None,
    by_property_flag: bool,
    by_tenant_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Deposits the portfolio still holds and must eventually return."""

    rows = PortfolioReportService(app.database, app.audit).deposit_liability()
    if lease_code is not None:
        rows = [row for row in rows if row.lease_code == lease_code]
    if by_property_flag or by_tenant_flag:
        header = "tenant" if by_tenant_flag else "property"
        totals = sum_by(
            rows, key="tenant" if by_tenant_flag else "property_code", value="balance_cents"
        )
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, totals_csv(totals), unit="parties")
        text = table(
            [header, "leases", "held"],
            [[item.key, str(item.rows), money_column(item.total)] for item in totals],
        )
        return EXIT_ANSWERED, choose(app.json_mode, totals, text or "no deposits held")
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposits_csv(rows), unit="deposits")
    if not rows:
        return EXIT_ANSWERED, choose(app.json_mode, [], "no deposits held")
    text = table(
        ["lease", "tenant", "property", "status", "held", "released", "balance"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.status,
                money_column(row.held_cents),
                money_column(row.released_cents),
                money_column(row.balance_cents),
            ]
            for row in rows
        ],
    )
    text += "\n\n" + f"held in total {money_column(sum(row.balance_cents for row in rows))}"
    return EXIT_ANSWERED, choose(app.json_mode, rows, text)
