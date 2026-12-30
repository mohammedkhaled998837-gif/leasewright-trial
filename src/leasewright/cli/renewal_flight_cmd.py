"""The renewals already in flight: what is waiting to start and what a month decided."""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    renewals_month_by_outcome_csv,
    renewals_month_by_property_csv,
    renewals_month_csv,
    renewals_pending_by_month_csv,
    renewals_pending_by_property_csv,
    renewals_pending_csv,
)
from leasewright.service.renewal_months import RenewalMonthService
from leasewright.service.renewal_months import by_outcome as renewals_by_outcome
from leasewright.service.renewal_pipeline import RenewalPipelineService


@report_group.command("renewals-pending")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Count the pending renewals per property instead of listing every renewal.",
)
@click.option(
    "--by-month",
    "by_month_flag",
    is_flag=True,
    help="Count the pending renewals by the month the successor was due to start.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_renewals_pending(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    by_property_flag: bool,
    by_month_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Renewals already exercised whose successor lease is still not running."""
    target = app.day_of(as_of)
    service = RenewalPipelineService(app.database, app.audit)
    rows = service.pending(as_of=target)
    if property_code is not None:
        rows = [row for row in rows if row.property_code == property_code]
    if by_month_flag:
        months = service.pending_by_month(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, renewals_pending_by_month_csv(months), unit="months"
            )
        return answer_table(
            app,
            ["month", "renewals", "late", "no successor"],
            [
                [item.month, str(item.renewals), str(item.late), str(item.no_successor)]
                for item in months
            ],
            payload=months,
            empty="no renewals waiting to be activated",
        )
    if by_property_flag:
        totals = service.pending_by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, renewals_pending_by_property_csv(totals), unit="properties"
            )
        return answer_table(
            app,
            ["property", "renewals", "late", "no successor"],
            [
                [item.property_code, str(item.renewals), str(item.late), str(item.no_successor)]
                for item in totals
            ],
            payload=totals,
            empty="no renewals waiting to be activated",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, renewals_pending_csv(rows), unit="renewals")
    return answer_table(
        app,
        [
            "lease",
            "tenant",
            "property",
            "exercised",
            "current end",
            "successor",
            "starts",
            "status",
            "late",
        ],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                "-" if row.exercised_on is None else row.exercised_on.isoformat(),
                row.current_end.isoformat(),
                row.successor_code or "missing",
                "-" if row.successor_start is None else row.successor_start.isoformat(),
                row.successor_status or "-",
                "yes" if row.is_late else "no",
            ]
            for row in rows
        ],
        payload=rows,
        empty="no renewals waiting to be activated",
    )


@report_group.command("renewals-month")
@click.option("--month", required=True, help="The month to report, as YYYY-MM.")
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Count the month's renewals per property instead of listing every renewal.",
)
@click.option(
    "--by-outcome",
    "by_outcome_flag",
    is_flag=True,
    help="Count the month's renewals by outcome instead of listing every renewal.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_renewals_month(
    app: AppContext,
    month: str,
    by_property_flag: bool,
    by_outcome_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """The renewals of one month: what was exercised and what lapsed unexercised."""
    service = RenewalMonthService(app.database, app.audit)
    rows = service.month(month=month)
    if by_outcome_flag:
        outcomes = renewals_by_outcome(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, renewals_month_by_outcome_csv(outcomes), unit="outcomes"
            )
        return answer_table(
            app,
            ["outcome", "renewals"],
            [[item.outcome, str(item.renewals)] for item in outcomes],
            payload=outcomes,
            empty=f"no renewal in {month}",
        )
    if by_property_flag:
        totals = service.by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, renewals_month_by_property_csv(totals), unit="properties"
            )
        return answer_table(
            app,
            ["property", "renewals", "exercised", "lapsed"],
            [
                [item.property_code, str(item.renewals), str(item.exercised), str(item.lapsed)]
                for item in totals
            ],
            payload=totals,
            empty=f"no renewal in {month}",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, renewals_month_csv(rows), unit="renewals")
    return answer_table(
        app,
        ["outcome", "lease", "tenant", "property", "date", "detail"],
        [
            [
                row.outcome,
                row.lease_code,
                row.tenant,
                row.property_code,
                row.when.isoformat(),
                row.detail,
            ]
            for row in rows
        ],
        payload=rows,
        empty=f"no renewal in {month}",
    )
