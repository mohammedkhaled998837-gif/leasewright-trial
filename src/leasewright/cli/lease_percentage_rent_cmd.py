"""Percentage rent: the breakpoint, the reported sales and the assessment."""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.calendar_math import Period
from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.lease_cmd import lease_group
from leasewright.cli.options import SEPARATE_BILL_TAX_OPTION
from leasewright.cli.render import choose, key_values, money_column
from leasewright.service.percentage_rent_billing import PercentageRentBillingService
from leasewright.store.percentage_rent import PercentageRentStore

# This group attaches itself to the lease group when this module is imported,
# so registration is the import itself.
GROUPS: tuple[click.Group, ...] = ()


@lease_group.group("percentage-rent")
def percentage_rent_group() -> None:
    """Manage percentage rent on sales above a breakpoint."""


@percentage_rent_group.command("set")
@click.argument("lease_code")
@click.option("--breakpoint-cents", required=True, type=int)
@click.option("--rate-bp", required=True, type=int, help="Basis points, so 6% is 600.")
@click.option("--year-start-month", default=1, show_default=True, type=click.IntRange(1, 12))
@pass_app
def percentage_rent_set(
    app: AppContext, lease_code: str, breakpoint_cents: int, rate_bp: int, year_start_month: int
) -> tuple[int, str]:
    """Attach or replace a lease's percentage rent term."""

    lease = app.lease(lease_code)
    term = PercentageRentStore(app.database, app.audit).set_term(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        breakpoint_cents=breakpoint_cents,
        rate_bp=rate_bp,
        lease_year_start_month=year_start_month,
    )
    text = key_values(
        [
            ("lease", lease_code),
            ("breakpoint", money_column(term.breakpoint_cents)),
            ("rate bp", str(term.rate_bp)),
            ("lease year starts", f"month {term.lease_year_start_month}"),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, term, text)


@percentage_rent_group.command("report")
@click.argument("lease_code")
@click.option("--from", "period_start", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--to", "period_end", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--sales-cents", required=True, type=int)
@pass_app
def percentage_rent_report(
    app: AppContext, lease_code: str, period_start: datetime, period_end: datetime, sales_cents: int
) -> tuple[int, str]:
    """File a sales figure for a period."""

    lease = app.lease(lease_code)
    report = PercentageRentStore(app.database, app.audit).record_sales(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        period=Period(period_start.date(), period_end.date()),
        gross_sales_cents=sales_cents,
    )
    text = key_values(
        [
            ("lease", lease_code),
            ("period", f"{report.period.start} to {report.period.end}"),
            ("gross sales", money_column(report.gross_sales_cents)),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, report, text)


@percentage_rent_group.command("correct-sales")
@click.argument("lease_code")
@click.option("--from", "period_start", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--to", "period_end", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--sales-cents", required=True, type=int)
@click.option("--reason", required=True)
@pass_app
def percentage_rent_correct_sales(
    app: AppContext,
    lease_code: str,
    period_start: datetime,
    period_end: datetime,
    sales_cents: int,
    reason: str,
) -> tuple[int, str]:
    """Replace a sales figure already filed for exactly this period."""

    lease = app.lease(lease_code)
    report = PercentageRentStore(app.database, app.audit).correct_sales(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        period=Period(period_start.date(), period_end.date()),
        gross_sales_cents=sales_cents,
        reason=reason,
    )
    text = key_values(
        [
            ("lease", lease_code),
            ("period", f"{report.period.start} to {report.period.end}"),
            ("gross sales", money_column(report.gross_sales_cents)),
            ("reason", reason),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, report, text)


@percentage_rent_group.command("bill")
@click.argument("lease_code")
@click.option("--day", default=None, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option(
    "--apply",
    "apply_now",
    is_flag=True,
    help="Put the adjustment on the tenant's account.",
)
@SEPARATE_BILL_TAX_OPTION
@pass_app
def percentage_rent_bill(
    app: AppContext,
    lease_code: str,
    day: datetime | None,
    apply_now: bool,
    tax_rate_bp: int | None,
) -> tuple[int, str]:
    """Bill or credit the percentage rent the year's sales imply."""
    result = PercentageRentBillingService(app.database, app.audit).bill(
        lease_code=lease_code,
        day=app.today if day is None else day.date(),
        apply=apply_now,
        tax_rate_bp=tax_rate_bp,
        default_tax_rate_bp=app.config.tax_rate_bp,
        **app.stamp_kwargs(),
    )
    text = key_values(
        [
            ("lease", result.lease_code),
            ("lease year", f"{result.lease_year_start} to {result.lease_year_end}"),
            ("adjustment", money_column(result.adjustment_cents)),
            ("invoice", result.invoice_number or "-"),
            ("applied", "yes" if result.applied else "no"),
            ("note", result.note),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, result, text)


@percentage_rent_group.command("assess")
@click.argument("lease_code")
@click.option("--day", default=None, type=click.DateTime(formats=["%Y-%m-%d"]))
@pass_app
def percentage_rent_assess(
    app: AppContext, lease_code: str, day: datetime | None
) -> tuple[int, str]:
    """Assess the lease year against reported sales."""

    lease = app.lease(lease_code)
    target = app.today if day is None else day.date()
    assessment = PercentageRentStore(app.database, app.audit).assess(lease.id, day=target)
    text = key_values(
        [
            ("lease year", f"{assessment.lease_year.start} to {assessment.lease_year.end}"),
            ("cumulative sales", money_column(assessment.cumulative_sales_cents)),
            ("computed", money_column(assessment.computed_cents)),
            ("already billed", money_column(assessment.already_billed_cents)),
            ("adjustment", money_column(assessment.adjustment_cents)),
            ("credit", "yes" if assessment.is_credit else "no"),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, assessment, text)
