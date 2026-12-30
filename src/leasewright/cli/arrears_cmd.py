"""The arrears report: what is owed, how late, and when they last paid.

Its own module because the money reports file had grown past the size where the next report belongs
beside it.
"""

from __future__ import annotations

from datetime import date, datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_section
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    arrears_aging_csv,
    arrears_by_band_csv,
    arrears_by_bucket_csv,
    arrears_by_month_csv,
    arrears_csv,
    totals_csv,
)
from leasewright.service.arrears import (
    ArrearsAgingService,
    ArrearsRow,
    ArrearsService,
    total_outstanding,
)
from leasewright.service.arrears import by_band as arrears_by_band
from leasewright.service.reports import AGING_BUCKETS
from leasewright.service.totals import sum_by


@report_group.command("arrears")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--min-days",
    default=0,
    show_default=True,
    type=click.IntRange(min=0),
    help="Only leases this many days late or more.",
)
@click.option(
    "--by-property",
    is_flag=True,
    help="Add the arrears up per property instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant",
    is_flag=True,
    help="Add the arrears up per tenant instead of listing every lease.",
)
@click.option(
    "--by-month",
    "by_month",
    is_flag=True,
    help="Add the arrears up per month the oldest unpaid invoice fell due in.",
)
@click.option(
    "--by-band",
    "by_band",
    is_flag=True,
    help="Band the arrears by how late the money is instead of listing every lease.",
)
@click.option(
    "--aging",
    "aging",
    is_flag=True,
    help="Spread each lease's arrears across the ageing buckets.",
)
@click.option(
    "--by-bucket",
    "by_bucket",
    is_flag=True,
    help="State the arrears ladder one rung per line instead of lease by lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_arrears(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    min_days: int,
    by_property: bool,
    by_tenant: bool,
    by_month: bool,
    by_band: bool,
    aging: bool,
    by_bucket: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Arrears per lease: what is owed, how late, and when they last paid."""
    target = app.day_of(as_of)
    if by_bucket:
        service = ArrearsAgingService(app.database, app.audit)
        rungs = service.bucket_rows(service.rows(as_of=target, property_code=property_code))
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, arrears_by_bucket_csv(rungs), unit="buckets")
        body = table(
            ["bucket", "leases", "owed"],
            [
                [item.bucket, str(item.leases), money_column(item.outstanding_cents)]
                for item in rungs
            ],
        )
        owed = sum(item.outstanding_cents for item in rungs)
        if owed:
            body = section(body, f"owed {money_column(owed)}")
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "bucket": item.bucket,
                    "leases": item.leases,
                    "outstanding_cents": item.outstanding_cents,
                }
                for item in rungs
            ],
            body or "nothing is owed in this window",
        )
    if aging:
        return _arrears_aging(app, target, property_code, csv_path)
    rows = ArrearsService(app.database, app.audit).by_lease(
        as_of=target, property_code=property_code, min_days_late=min_days
    )
    if by_band:
        bands = arrears_by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, arrears_by_band_csv(bands), unit="bands")
        body = table(
            ["band", "leases", "owed"],
            [[item.band, str(item.leases), money_column(item.outstanding_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "nothing is owed in this window")
    if by_month:
        return _arrears_by_month(app, rows, csv_path)
    if by_tenant:
        return _arrears_grouped(app, rows, "tenant", "tenants", csv_path)
    if by_property:
        return _arrears_grouped(app, rows, "property_code", "properties", csv_path)
    if csv_path is not None:
        text = arrears_csv(app.database, app.audit, as_of=target, property_code=property_code)
        return write_sheet_answer(app, csv_path, text, unit="leases")
    return answer_section(
        app,
        ["lease", "tenant", "property", "invoices", "oldest due", "days late", "owed", "last paid"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                str(row.open_invoices),
                row.oldest_due.isoformat(),
                str(row.days_late),
                money_column(row.outstanding_cents),
                row.last_paid_on.isoformat() if row.last_paid_on else "never",
            ]
            for row in rows
        ],
        payload={"rows": rows, "total_outstanding_cents": total_outstanding(rows)},
        footer=f"total owed  {money_column(total_outstanding(rows))}",
        empty="nothing in arrears",
    )


def _arrears_grouped(
    app: AppContext,
    rows: list[ArrearsRow],
    key: str,
    unit: str,
    csv_path: str | None,
) -> tuple[int, str]:
    """The arrears added up by one column of the lease row, with the lease count beside it."""
    totals = sum_by(rows, key=key, value="outstanding_cents")
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, totals_csv(totals), unit=unit)
    header = "tenant" if key == "tenant" else "property"
    text = table(
        [header, "leases", "owed"],
        [[item.key, str(item.rows), money_column(item.total)] for item in totals],
    )
    return EXIT_ANSWERED, choose(app.json_mode, totals, text or "nothing is owed in this window")


def _arrears_aging(
    app: AppContext, target: date, property_code: str | None, csv_path: str | None
) -> tuple[int, str]:
    """Each lease's arrears spread across the buckets, so the money nobody is chasing shows."""
    service = ArrearsAgingService(app.database, app.audit)
    rows = service.rows(as_of=target, property_code=property_code)
    labels = [label for _, label in AGING_BUCKETS]
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, arrears_aging_csv(rows), unit="leases")
    body = table(
        ["lease", "tenant", "property", *labels, "total"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                *[money_column(row.amount_in(position)) for position in range(len(labels))],
                money_column(row.total_cents),
            ]
            for row in rows
        ],
    )
    if rows:
        totals = service.bucket_totals(rows)
        closing = "  ".join(f"{label} {money_column(total)}" for label, total in totals)
        body = section(body, f"{len(rows)} lease(s)  {closing}")
    payload = {
        "leases": [
            {
                "lease_code": row.lease_code,
                "tenant": row.tenant,
                "property_code": row.property_code,
                "buckets": {
                    label: row.amount_in(position) for position, label in enumerate(labels)
                },
                "total_cents": row.total_cents,
            }
            for row in rows
        ],
        "buckets": {label: total for label, total in service.bucket_totals(rows)},
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "nothing is owed in this window")


def _arrears_by_month(
    app: AppContext, rows: list[ArrearsRow], csv_path: str | None
) -> tuple[int, str]:
    """The arrears added up by the month the oldest unpaid invoice fell due in."""
    months: dict[str, list[ArrearsRow]] = {}
    for row in rows:
        months.setdefault(row.oldest_due.strftime("%Y-%m"), []).append(row)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, arrears_by_month_csv(months), unit="months")
    body = table(
        ["month", "leases", "owed"],
        [
            [month, str(len(items)), money_column(sum(item.outstanding_cents for item in items))]
            for month, items in sorted(months.items())
        ],
    )
    return EXIT_ANSWERED, choose(
        app.json_mode,
        [
            {
                "month": month,
                "leases": len(items),
                "outstanding_cents": sum(item.outstanding_cents for item in items),
            }
            for month, items in sorted(months.items())
        ],
        body or "nothing is owed in this window",
    )
