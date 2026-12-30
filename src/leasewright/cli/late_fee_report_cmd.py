"""The late payment interest report.

Its own module: `report_money_cmd` is already past the size where the next command belongs in
it, and this one has a rule of its own - the rate and the grace period come from the lease, so
the command takes them rather than guessing.
"""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    late_fees_band_csv,
    late_fees_by_month_csv,
    late_fees_by_quarter_csv,
    late_fees_csv,
    totals_csv,
)
from leasewright.service.late_fees import LateFeeRow, LateFeeService
from leasewright.service.late_fees import by_band as late_fee_by_band
from leasewright.service.totals import sum_by


@report_group.command("late-fees")
@AS_OF_OPTION
@click.option(
    "--percent-bp",
    required=True,
    type=click.IntRange(min=0),
    help="Monthly interest in basis points, as the lease states it.",
)
@click.option("--grace-days", default=0, show_default=True, type=click.IntRange(min=0))
@click.option(
    "--min-days",
    default=1,
    show_default=True,
    type=click.IntRange(min=1),
    help="Only invoices at least this many days late.",
)
@click.option("--lease", "lease_code", default=None, help="Only this lease's invoices.")
@PROPERTY_OPTION
@click.option(
    "--by-tenant",
    "by_tenant",
    is_flag=True,
    help="Add the interest up per tenant instead of listing every invoice.",
)
@click.option(
    "--by-band",
    "by_band",
    is_flag=True,
    help="Band the interest by how late the invoice is instead of listing every one.",
)
@click.option(
    "--by-month",
    "by_month",
    is_flag=True,
    help="Add the interest up per month the invoices fell due in.",
)
@click.option(
    "--by-quarter",
    "by_quarter",
    is_flag=True,
    help="Add the interest up per quarter the invoices fell due in.",
)
@click.option(
    "--by-property",
    is_flag=True,
    help="Add the interest up per property instead of listing every invoice.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_late_fees(  # noqa: PLR0911, PLR0912 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    percent_bp: int,
    grace_days: int,
    min_days: int,
    lease_code: str | None,
    property_code: str | None,
    by_property: bool,
    by_tenant: bool,
    by_month: bool,
    by_quarter: bool,
    by_band: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Interest owed on overdue invoices, from the rate the lease states."""
    target = app.day_of(as_of)
    rows = LateFeeService(app.database, app.audit).fees(
        as_of=target, percent_bp=percent_bp, grace_days=grace_days, property_code=property_code
    )
    rows = [row for row in rows if row.days_late >= min_days]
    if lease_code is not None:
        rows = [row for row in rows if row.lease_code == lease_code]
    if by_band:
        bands = late_fee_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, late_fees_band_csv(bands), unit="bands")
        text = table(
            ["band", "invoices", "interest"],
            [[item.band, str(item.invoices), money_column(item.fee_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, text or "nothing is overdue")
    if by_quarter:
        quarters: dict[str, list[LateFeeRow]] = {}
        for row in rows:
            quarters.setdefault(
                f"{row.due_date.year}-Q{(row.due_date.month - 1) // 3 + 1}", []
            ).append(row)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, late_fees_by_quarter_csv(quarters), unit="quarters"
            )
        text = table(
            ["quarter", "invoices", "interest"],
            [
                [quarter, str(len(lines)), money_column(sum(line.fee_cents for line in lines))]
                for quarter, lines in sorted(quarters.items())
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "quarter": quarter,
                    "invoices": len(lines),
                    "fee_cents": sum(line.fee_cents for line in lines),
                }
                for quarter, lines in sorted(quarters.items())
            ],
            text or "nothing is overdue",
        )
    if by_month:
        months: dict[str, list[LateFeeRow]] = {}
        for row in rows:
            months.setdefault(row.due_date.strftime("%Y-%m"), []).append(row)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, late_fees_by_month_csv(months), unit="months")
        text = table(
            ["month", "invoices", "interest"],
            [
                [month, str(len(lines)), money_column(sum(line.fee_cents for line in lines))]
                for month, lines in sorted(months.items())
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "month": month,
                    "invoices": len(lines),
                    "fee_cents": sum(line.fee_cents for line in lines),
                }
                for month, lines in sorted(months.items())
            ],
            text or "nothing is overdue",
        )
    if by_tenant:
        tenants = sum_by(rows, key="tenant", value="fee_cents")
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, totals_csv(tenants), unit="tenants")
        text = table(
            ["tenant", "invoices", "interest"],
            [[item.key, str(item.rows), money_column(item.total)] for item in tenants],
        )
        return EXIT_ANSWERED, choose(app.json_mode, tenants, text or "nothing is overdue")
    if by_property:
        totals = sum_by(rows, key="property_code", value="fee_cents")
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, totals_csv(totals), unit="properties")
        text = table(
            ["property", "invoices", "interest"],
            [[item.key, str(item.rows), money_column(item.total)] for item in totals],
        )
        return EXIT_ANSWERED, choose(app.json_mode, totals, text or "nothing is overdue")
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, late_fees_csv(rows), unit="invoices")
    total = sum(row.fee_cents for row in rows)
    text = table(
        ["invoice", "lease", "tenant", "due", "days late", "months", "owed", "interest"],
        [
            [
                row.invoice_number,
                row.lease_code,
                row.tenant,
                row.due_date.isoformat(),
                str(row.days_late),
                str(row.months_charged),
                money_column(row.outstanding_cents),
                money_column(row.fee_cents),
            ]
            for row in rows
        ],
    )
    if rows:
        text += f"\n\ninterest in total {money_column(total)}"
    return EXIT_ANSWERED, choose(
        app.json_mode, {"rows": rows, "fee_cents": total}, text or "nothing is overdue"
    )
