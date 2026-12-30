"""The leases that were not billed for a period."""

from __future__ import annotations

from dataclasses import asdict

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    billing_gaps_csv,
    gaps_by_kind_csv,
    gaps_by_property_csv,
    gaps_by_tenant_csv,
)
from leasewright.service.billing_gaps import (
    BillingGapService,
    by_gap,
    by_property,
    by_tenant,
)


@report_group.command("billing-gaps")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Count the gaps per property instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Count the gaps per tenant instead of listing every lease.",
)
@click.option(
    "--by-gap",
    "by_gap_flag",
    is_flag=True,
    help="Count the gaps by kind instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_billing_gaps(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: object,
    property_code: str | None,
    by_property_flag: bool,
    by_tenant_flag: bool,
    by_gap_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Which running leases have no issued invoice for the month of the day given."""
    service = BillingGapService(app.database, app.audit)
    rows = service.rows(day=app.day_of(as_of), property_code=property_code)  # type: ignore[arg-type]
    if by_gap_flag:
        kinds = by_gap(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, gaps_by_kind_csv(kinds), unit="kinds")
        body = table(
            ["gap", "leases"],
            [[item.gap, str(item.leases)] for item in kinds],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [{"gap": item.gap, "leases": item.leases} for item in kinds],
            body or "every running lease has an issued invoice this month",
        )
    if by_tenant_flag:
        tenants = by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, gaps_by_tenant_csv(tenants), unit="tenants")
        body = table(
            ["tenant", "leases", "no invoice", "draft only"],
            [
                [item.tenant, str(item.leases), str(item.missing), str(item.draft)]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "tenant": item.tenant,
                    "leases": item.leases,
                    "missing": item.missing,
                    "draft": item.draft,
                }
                for item in tenants
            ],
            body or "every running lease has an issued invoice this month",
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, gaps_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "leases", "no invoice", "draft only"],
            [
                [item.property_code, str(item.leases), str(item.missing), str(item.draft)]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "leases": item.leases,
                    "missing": item.missing,
                    "draft": item.draft,
                }
                for item in totals
            ],
            body or "every running lease has an issued invoice this month",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, billing_gaps_csv(rows), unit="leases")
    count, missing = service.totals(rows)
    body = table(
        ["lease", "tenant", "property", "period", "gap"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.period_start.isoformat(),
                row.gap,
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(body, f"{count} lease(s) unbilled  {missing} with no invoice at all")
    payload = {
        "leases": [{**asdict(row), "is_missing": row.is_missing} for row in rows],
        "missing": missing,
    }
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, body or "every running lease has an issued invoice"
    )


GROUPS = ()
