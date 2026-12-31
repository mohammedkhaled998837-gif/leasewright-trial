"""The aged receivables: the ladder of what is owed and how late it is.

Its own module because the money reports file had grown past the size where the next report belongs
beside it.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION
from leasewright.cli.render import choose, key_values, money_column, section, table
from leasewright.cli.report_cmd import report_group
from leasewright.io.exports import aging_csv
from leasewright.service.reports import ReportService, aging_by_bucket
from leasewright.service.reports import aging_by_tenant as aging_by_tenant_rows


@report_group.command("aging")
@AS_OF_OPTION
@click.option("--lease", "lease_code", default=None)
@click.option("--bucket", "bucket", default=None, help="Only this bucket, e.g. 90+.")
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the open money up per property instead of listing every invoice.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the open money up per tenant instead of listing every invoice.",
)
@click.option(
    "--by-bucket",
    "by_bucket_flag",
    is_flag=True,
    help="State the ladder one rung per line instead of listing every invoice.",
)
@pass_app
def report_aging(
    app: AppContext,
    as_of: datetime | None,
    lease_code: str | None,
    bucket: str | None,
    by_property_flag: bool,
    by_bucket_flag: bool,
    by_tenant_flag: bool,
) -> tuple[int, str]:
    """Outstanding invoices bucketed by days past due."""

    target = app.day_of(as_of)
    if by_tenant_flag:
        tenants = aging_by_tenant_rows(
            ReportService(app.database, app.audit).aging(
                as_of=target, lease_code=lease_code, bucket=bucket
            )
        )
        body = table(
            ["tenant", "invoices", "oldest days", "outstanding"],
            [
                [
                    item.tenant,
                    str(item.invoices),
                    str(item.oldest_days),
                    money_column(item.outstanding_cents),
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "tenant": item.tenant,
                    "invoices": item.invoices,
                    "oldest_days": item.oldest_days,
                    "outstanding_cents": item.outstanding_cents,
                }
                for item in tenants
            ],
            body or "nothing is outstanding",
        )
    if by_bucket_flag:
        rungs = aging_by_bucket(
            ReportService(app.database, app.audit).aging(
                as_of=target, lease_code=lease_code, bucket=bucket
            )
        )
        body = table(
            ["bucket", "invoices", "leases", "outstanding"],
            [
                [
                    item.bucket,
                    str(item.invoices),
                    str(item.leases),
                    money_column(item.outstanding_cents),
                ]
                for item in rungs
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "bucket": item.bucket,
                    "invoices": item.invoices,
                    "leases": item.leases,
                    "outstanding_cents": item.outstanding_cents,
                }
                for item in rungs
            ],
            body or "nothing is outstanding",
        )
    if by_property_flag:
        properties = ReportService(app.database, app.audit).aging_by_property(
            as_of=target, lease_code=lease_code, bucket=bucket
        )
        body = table(
            ["property", "invoices", "leases", "outstanding", "oldest", "over 90"],
            [
                [
                    item.property_code,
                    str(item.invoices),
                    str(item.leases),
                    money_column(item.outstanding_cents),
                    f"{item.oldest_days_late} d",
                    money_column(item.over_ninety_cents),
                ]
                for item in properties
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "invoices": item.invoices,
                    "leases": item.leases,
                    "outstanding_cents": item.outstanding_cents,
                    "oldest_days_late": item.oldest_days_late,
                    "over_ninety_cents": item.over_ninety_cents,
                }
                for item in properties
            ],
            body or "nothing is outstanding",
        )
    rows = ReportService(app.database, app.audit).aging(
        as_of=target, lease_code=lease_code, bucket=bucket
    )
    totals: dict[str, int] = {}
    for row in rows:
        totals[row.bucket] = totals.get(row.bucket, 0) + row.outstanding_cents
    body = table(
        ["lease", "tenant", "invoice", "due", "days", "bucket", "outstanding"],
        [
            [
                row.lease_code,
                row.tenant,
                row.invoice_number,
                row.due_date.isoformat(),
                str(row.days_late),
                row.bucket,
                money_column(row.outstanding_cents),
            ]
            for row in rows
        ],
    )
    summary = "  ".join(
        f"{bucket} {money_column(amount)}" for bucket, amount in sorted(totals.items())
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {"rows": rows, "totals": totals},
        section(body, summary or "nothing outstanding"),
    )


@report_group.command("aging-export")
@AS_OF_OPTION
@click.option("--lease", "lease_code", default=None)
@click.argument("target", type=click.Path(dir_okay=False, writable=True))
@pass_app
def report_aging_export(
    app: AppContext, as_of: datetime | None, lease_code: str | None, target: str
) -> tuple[int, str]:
    """Write the aged receivables to a spreadsheet."""

    day = app.today if as_of is None else as_of.date()
    text = aging_csv(app.database, app.audit, as_of=day, lease_code=lease_code)
    Path(target).write_text(text, encoding="utf-8")
    rows_written = max(text.count("\n") - 1, 0)
    body = key_values([("file", target), ("invoices", str(rows_written))])
    return EXIT_ANSWERED, choose(app.json_mode, {"path": target, "rows": rows_written}, body)
