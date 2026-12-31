"""Renewal reports: the pipeline, the month, the gaps and what a successor will bill.

These live apart from the money reports because they answer about leases rather than
about cash: what is in flight, what a month decided, and what a draft successor will
bill when it is activated.
"""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import money_column
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import (
    renewal_forecast_by_property_csv,
    renewal_forecast_csv,
    renewal_gaps_by_property_csv,
    renewal_gaps_csv,
    renewal_pipeline_csv,
    renewals_stage_csv,
    renewals_tenant_csv,
)
from leasewright.service.renewal_forecast import RenewalForecastService, SuccessorForecast
from leasewright.service.renewal_gaps import RenewalGapRow, RenewalGapService
from leasewright.service.renewal_pipeline import RenewalPipelineService
from leasewright.service.renewal_pipeline import by_stage as pipeline_by_stage
from leasewright.service.renewal_pipeline import by_tenant as pipeline_by_tenant


@report_group.command("renewal-forecast")
@click.option("--months", default=12, show_default=True, type=click.IntRange(1, 60))
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the waiting successors up per property instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_renewal_forecast(
    app: AppContext, months: int, by_property_flag: bool, csv_path: str | None
) -> tuple[int, str]:
    """What each waiting successor will bill, and any month already invoiced."""
    service = RenewalForecastService(app.database, app.audit)
    rows = service.forecast(months=months)
    if by_property_flag:
        totals = service.by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, renewal_forecast_by_property_csv(totals), unit="properties"
            )
        return answer_table(
            app,
            ["property", "successors", "billing", "clashes"],
            [
                [
                    item.property_code,
                    str(item.successors),
                    money_column(item.billing_cents),
                    str(item.clashing),
                ]
                for item in totals
            ],
            payload=totals,
            empty="no successor is waiting to start",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, renewal_forecast_csv(rows), unit="successors")
    return answer_table(
        app,
        ["lease", "successor", "tenant", "property", "months", "first rent", "total", "clashes"],
        [
            [
                *successor_columns(row),
                str(len(row.months)),
                money_column(row.months[0].rent_cents) if row.months else "-",
                money_column(row.total_cents),
                ", ".join(row.clashes) or "-",
            ]
            for row in rows
        ],
        payload=rows,
        empty="no successor is waiting to be activated",
    )


@report_group.command("renewal-gaps")
@click.option("--lease", "lease_code", default=None, help="Only the renewal of this lease.")
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Count the gaps per property instead of listing every renewal.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_renewal_gaps(
    app: AppContext, lease_code: str | None, by_property_flag: bool, csv_path: str | None
) -> tuple[int, str]:
    """What each renewal's successor did not inherit from the lease it replaced."""
    service = RenewalGapService(app.database, app.audit)
    rows = service.gaps()
    gapped = [row for row in rows if row.has_gap]
    if lease_code is not None:
        gapped = [row for row in gapped if row.lease_code == lease_code]
    if by_property_flag:
        totals = service.by_property(gapped)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, renewal_gaps_by_property_csv(totals), unit="properties"
            )
        return answer_table(
            app,
            ["property", "renewals", "missing charges", "escalations", "abatements"],
            [
                [
                    total.property_code,
                    str(total.renewals),
                    str(total.missing_charges),
                    str(total.missing_escalations),
                    str(total.missing_abatements),
                ]
                for total in totals
            ],
            payload=totals,
            empty="no renewal left anything behind",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, renewal_gaps_csv(gapped), unit="renewals")
    return answer_table(
        app,
        [
            "lease",
            "successor",
            "tenant",
            "property",
            "missing charges",
            "escalations",
            "abatements",
        ],
        [
            [
                *successor_columns(row),
                ", ".join(row.missing_charges) or "-",
                str(row.missing_escalations),
                str(row.missing_abatements),
            ]
            for row in gapped
        ],
        payload=gapped,
        empty="no renewal left a term behind",
    )


@report_group.command("renewal-pipeline")
@AS_OF_OPTION
@click.option("--within-days", default=90, show_default=True, type=click.IntRange(min=0))
@click.option("--stage", "stage", default=None, help="Only one stage, e.g. decision due.")
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Count the renewals per tenant instead of listing every renewal.",
)
@click.option(
    "--by-stage",
    "by_stage_flag",
    is_flag=True,
    help="Count the renewals per stage instead of listing every renewal.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_renewal_pipeline(
    app: AppContext,
    as_of: datetime | None,
    within_days: int,
    stage: str | None,
    by_stage_flag: bool,
    by_tenant_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Every renewal in flight: decisions due, successors not yet running, and late ones."""
    target = app.day_of(as_of)
    rows = RenewalPipelineService(app.database, app.audit).pipeline(
        as_of=target, within_days=within_days
    )
    if stage is not None:
        rows = [row for row in rows if row.stage == stage]
    if by_tenant_flag:
        tenants = pipeline_by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, renewals_tenant_csv(tenants), unit="tenants")
        return answer_table(
            app,
            ["tenant", "renewals", "soonest"],
            [[item.tenant, str(item.renewals), f"{item.soonest_days} d"] for item in tenants],
            payload=tenants,
            empty="no renewal is in flight",
        )
    if by_stage_flag:
        stages = pipeline_by_stage(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, renewals_stage_csv(stages), unit="stages")
        return answer_table(
            app,
            ["stage", "renewals", "soonest"],
            [[item.stage, str(item.renewals), f"{item.soonest_days} d"] for item in stages],
            payload=stages,
            empty="no renewal is in flight",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, renewal_pipeline_csv(rows), unit="renewals")
    return answer_table(
        app,
        ["stage", "lease", "tenant", "property", "date", "days", "detail"],
        [
            [
                row.stage,
                row.lease_code,
                row.tenant,
                row.property_code,
                row.when.isoformat(),
                str(row.days),
                row.detail,
            ]
            for row in rows
        ],
        payload=rows,
        empty="nothing in the renewal pipeline",
    )


def successor_columns(row: SuccessorForecast | RenewalGapRow) -> list[str]:
    """The four columns that name a renewal pair, in the order both reports print them."""
    return [row.lease_code, row.successor_code, row.tenant, row.property_code]
