"""Reports about money owed and money received.

Split from the portfolio reports so neither file carries every report: this half
answers what a tenant owes and what the bank shows, the other half answers what
the portfolio is worth and what is coming.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_section
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, key_values, money_column, section, table
from leasewright.cli.report_cmd import (
    PROPERTY_OPTION,
    period_options,
    report_group,
    write_sheet_answer,
)
from leasewright.io.exports import (
    cash_receipts_csv,
    receipts_by_method_csv,
    receipts_by_period_csv,
    receipts_by_property_csv,
    unapplied_band_csv,
    unapplied_by_lease_csv,
    unapplied_by_method_csv,
    unapplied_by_period_csv,
    unapplied_by_property_csv,
    unapplied_cash_csv,
    unapplied_tenant_csv,
)
from leasewright.service.cash_receipts import (
    CashReceiptRow,
    CashReceiptsService,
    by_method,
    by_period,
    totals_by_method,
)
from leasewright.service.cash_receipts import by_property as by_property_rows
from leasewright.service.unapplied_cash import (
    UnappliedCashService,
    UnappliedRow,
)
from leasewright.service.unapplied_cash import by_band as unapplied_by_band
from leasewright.service.unapplied_cash import by_method as unapplied_by_method
from leasewright.service.unapplied_cash import by_period as unapplied_by_period
from leasewright.service.unapplied_cash import by_tenant as unapplied_by_tenant


def cash_row(row: CashReceiptRow | UnappliedRow) -> list[str]:
    """The columns a cash row always shows, in the order both cash reports print them."""
    return [
        row.received_on.isoformat(),
        row.lease_code,
        row.tenant,
        row.method,
        row.reference or "-",
        money_column(row.amount_cents),
        money_column(row.unapplied_cents),
    ]


@report_group.command("unapplied-cash")
@AS_OF_OPTION
@click.option(
    "--min-age",
    default=0,
    show_default=True,
    type=click.IntRange(min=0),
    help="Only cash that has sat this many days or more.",
)
@click.option(
    "--by-lease",
    "by_lease",
    is_flag=True,
    help="Group the cash by the lease it arrived against instead of listing payments.",
)
@click.option(
    "--by-property",
    "by_property",
    is_flag=True,
    help="Add the unapplied cash up per property instead of listing every payment.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the unapplied cash up per tenant instead of listing every payment.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the unapplied cash by how long it has waited instead of listing every receipt.",
)
@click.option(
    "--by-method",
    "by_method_flag",
    is_flag=True,
    help="Add the unapplied cash up per payment method instead of listing every payment.",
)
@click.option(
    "--by-quarter",
    "by_quarter",
    is_flag=True,
    help="Add the unapplied cash up per calendar quarter instead of listing every payment.",
)
@click.option(
    "--by-year",
    "by_year",
    is_flag=True,
    help="Add the unapplied cash up per calendar year instead of listing every payment.",
)
@csv_option("Write the worklist to a spreadsheet instead of printing it.")
@pass_app
def report_unapplied_cash(  # noqa: PLR0911, PLR0912 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    min_age: int,
    by_lease: bool,
    by_property: bool,
    by_method_flag: bool,
    by_quarter: bool,
    by_year: bool,
    by_band_flag: bool,
    by_tenant_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Cash received that has not been put against an invoice."""
    target = app.day_of(as_of)
    service = UnappliedCashService(app.database, app.audit)
    if by_tenant_flag:
        tenants = unapplied_by_tenant(service.unapplied(as_of=target, min_age_days=min_age))
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, unapplied_tenant_csv(tenants), unit="tenants")
        body = table(
            ["tenant", "receipts", "unapplied", "oldest wait"],
            [
                [
                    item.tenant,
                    str(item.receipts),
                    money_column(item.unapplied_cents),
                    f"{item.oldest_days}d",
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, tenants, body or "nothing is unapplied")
    if by_band_flag:
        bands = unapplied_by_band(service.unapplied(as_of=target, min_age_days=min_age))
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, unapplied_band_csv(bands), unit="bands")
        body = table(
            ["band", "receipts", "unapplied"],
            [[item.band, str(item.receipts), money_column(item.unapplied_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "nothing is unapplied")
    if by_quarter or by_year:
        periods = unapplied_by_period(
            service.unapplied(as_of=target, min_age_days=min_age),
            months_per_period=3 if by_quarter else 12,
        )
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, unapplied_by_period_csv(periods), unit="periods"
            )
        body = table(
            ["period", "payments", "unapplied", "oldest"],
            [
                [
                    item.period,
                    str(item.payments),
                    money_column(item.unapplied_cents),
                    f"{item.oldest_days} d",
                ]
                for item in periods
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "period": item.period,
                    "payments": item.payments,
                    "unapplied_cents": item.unapplied_cents,
                    "oldest_days": item.oldest_days,
                }
                for item in periods
            ],
            body or "no cash is sitting unapplied",
        )
    if by_method_flag:
        methods = unapplied_by_method(service.unapplied(as_of=target, min_age_days=min_age))
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, unapplied_by_method_csv(methods), unit="methods"
            )
        body = table(
            ["method", "payments", "unapplied", "oldest"],
            [
                [
                    item.method,
                    str(item.payments),
                    money_column(item.unapplied_cents),
                    f"{item.oldest_days} d",
                ]
                for item in methods
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "method": item.method,
                    "payments": item.payments,
                    "unapplied_cents": item.unapplied_cents,
                    "oldest_days": item.oldest_days,
                }
                for item in methods
            ],
            body or "no cash is sitting unapplied",
        )
    if by_property:
        properties = service.by_property(as_of=target, min_age_days=min_age)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, unapplied_by_property_csv(properties), unit="properties"
            )
        body = table(
            ["property", "payments", "unapplied", "oldest"],
            [
                [
                    item.property_code,
                    str(item.payments),
                    money_column(item.unapplied_cents),
                    f"{item.oldest_days} d",
                ]
                for item in properties
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "payments": item.payments,
                    "unapplied_cents": item.unapplied_cents,
                    "oldest_days": item.oldest_days,
                }
                for item in properties
            ],
            body or "no cash is sitting unapplied",
        )
    rows = service.unapplied(as_of=target, min_age_days=min_age)
    if by_lease:
        leases = service.by_lease(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, unapplied_by_lease_csv(leases), unit="leases")
        count, held, stale = service.by_lease_totals(leases)
        body = table(
            ["lease", "tenant", "payments", "unapplied", "oldest"],
            [
                [
                    row.lease_code,
                    row.tenant,
                    str(row.payments),
                    money_column(row.unapplied_cents),
                    f"{row.oldest_days} days",
                ]
                for row in leases
            ],
        )
        if leases:
            body = section(
                body,
                f"{count} lease(s)  {money_column(held)} unapplied  {stale} stale past a month",
            )
        payload = {
            "leases": [{**asdict(row), "needs_chasing": row.needs_chasing} for row in leases],
            "unapplied_cents": held,
        }
        return EXIT_ANSWERED, choose(app.json_mode, payload, body or "no unapplied cash")
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, unapplied_cash_csv(rows), unit="payments")
    total = sum(row.unapplied_cents for row in rows)
    return answer_section(
        app,
        ["received", "lease", "tenant", "method", "reference", "amount", "unapplied", "age"],
        [[*cash_row(row), f"{row.age_days} days"] for row in rows],
        payload={"rows": rows, "unapplied_cents": total},
        footer=f"unapplied  {money_column(total)}",
        empty="no unapplied cash",
    )


@report_group.command("cash-receipts")
@period_options
@click.option("--method", default=None, help="Only one payment method.")
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property",
    is_flag=True,
    help="Add the cash up per property instead of listing every receipt.",
)
@click.option(
    "--by-method",
    "by_method_flag",
    is_flag=True,
    help="Add the cash up per payment method instead of listing every receipt.",
)
@click.option(
    "--by-quarter",
    "by_quarter",
    is_flag=True,
    help="Add the cash up per calendar quarter instead of listing every receipt.",
)
@click.option(
    "--by-year",
    "by_year",
    is_flag=True,
    help="Add the cash up per calendar year instead of listing every receipt.",
)
@csv_option("Write the receipts to a spreadsheet instead of printing them.")
@pass_app
def report_cash_receipts(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    period_start: datetime,
    period_end: datetime,
    method: str | None,
    property_code: str | None,
    by_property: bool,
    by_method_flag: bool,
    by_quarter: bool,
    by_year: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Cash received in the window, and how much of it is still unapplied."""
    window = {"period_start": period_start.date(), "period_end": period_end.date()}
    service = CashReceiptsService(app.database, app.audit)
    if by_quarter or by_year:
        receipts = service.receipts(**window, method=method, property_code=property_code)
        periods = by_period(receipts, months_per_period=3 if by_quarter else 12)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, receipts_by_period_csv(periods), unit="periods"
            )
        body = table(
            ["period", "payments", "received", "unapplied", "applied %"],
            [
                [
                    item.period,
                    str(item.payments),
                    money_column(item.received_cents),
                    money_column(item.unapplied_cents),
                    f"{item.applied_bp / 100:.1f}",
                ]
                for item in periods
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "period": item.period,
                    "payments": item.payments,
                    "received_cents": item.received_cents,
                    "unapplied_cents": item.unapplied_cents,
                    "applied_bp": item.applied_bp,
                }
                for item in periods
            ],
            body or "no cash arrived in this window",
        )
    if by_method_flag:
        rows = service.receipts(**window, method=method, property_code=property_code)
        methods = by_method(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, receipts_by_method_csv(methods), unit="methods"
            )
        body = table(
            ["method", "payments", "received", "unapplied"],
            [
                [
                    item.method,
                    str(item.payments),
                    money_column(item.received_cents),
                    money_column(item.unapplied_cents),
                ]
                for item in methods
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "method": item.method,
                    "payments": item.payments,
                    "received_cents": item.received_cents,
                    "unapplied_cents": item.unapplied_cents,
                }
                for item in methods
            ],
            body or "no cash arrived in this window",
        )
    if by_property:
        rows = service.receipts(**window, method=method, property_code=property_code)
        codes = service.payment_properties(**window, method=method)
        properties = by_property_rows(rows, codes)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, receipts_by_property_csv(properties), unit="properties"
            )
        body = table(
            ["property", "payments", "received", "unapplied", "applied %"],
            [
                [
                    item.property_code,
                    str(item.payments),
                    money_column(item.received_cents),
                    money_column(item.unapplied_cents),
                    f"{item.applied_bp / 100:.1f}",
                ]
                for item in properties
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "payments": item.payments,
                    "received_cents": item.received_cents,
                    "unapplied_cents": item.unapplied_cents,
                    "applied_bp": item.applied_bp,
                }
                for item in properties
            ],
            body or "no cash arrived in this window",
        )
    if csv_path is not None:
        text = cash_receipts_csv(
            app.database,
            app.audit,
            **window,
            method=method,
            property_code=property_code,
        )
        return write_sheet_answer(app, csv_path, text, unit="receipts")
    service = CashReceiptsService(app.database, app.audit)
    rows = service.receipts(**window, method=method, property_code=property_code)
    refunds = service.refunds(**window)
    refunded_total = sum(int(row["amount_cents"]) for row in refunds)
    received_total = sum(row.amount_cents for row in rows)
    body = table(
        ["received", "lease", "tenant", "method", "reference", "amount", "unapplied"],
        [cash_row(row) for row in rows],
    )
    totals = table(
        ["method", "received", "unapplied"],
        [
            [name, money_column(received), money_column(unapplied)]
            for name, received, unapplied in totals_by_method(rows)
        ],
    )
    refund_rows = table(
        ["refunded", "lease", "tenant", "amount", "reason"],
        [
            [
                str(row["refunded_on"]),
                str(row["lease_code"]),
                str(row["tenant"]),
                money_column(int(row["amount_cents"])),
                str(row["reason"]),
            ]
            for row in refunds
        ],
    )
    summary = key_values(
        [
            ("received", money_column(received_total)),
            ("refunded", money_column(refunded_total)),
            ("kept", money_column(received_total - refunded_total)),
        ]
    )
    parts = [body, totals, summary, *([refund_rows] if refunds else [])]
    return EXIT_ANSWERED, choose(
        app.json_mode,
        {
            "receipts": rows,
            "totals": [
                {"method": name, "received_cents": received, "unapplied_cents": unapplied}
                for name, received, unapplied in totals_by_method(rows)
            ],
            "refunds": refunds,
            "received_cents": received_total,
            "refunded_cents": refunded_total,
            "net_cents": received_total - refunded_total,
        },
        section(*parts) if rows or refunds else "nothing received in that window",
    )
