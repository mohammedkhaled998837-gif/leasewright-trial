"""What the renewals in a window did to the rent, in money and in basis points."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    renewal_uplift_csv,
    uplift_by_property_csv,
    uplift_by_tenant_csv,
)
from leasewright.service.renewal_uplift import RenewalUpliftService, by_property
from leasewright.service.renewal_uplift import by_tenant as uplift_by_tenant

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("renewal-uplift")
@click.option("--from", "from_date", required=True, type=DAY, help="First exercise date.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last exercise date.")
@PROPERTY_OPTION
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="Add the renewals up per tenant instead of listing every renewal.",
)
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="Add the renewals up per property instead of listing every renewal.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_renewal_uplift(
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    property_code: str | None,
    by_property_flag: bool,
    by_tenant_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """The rent before and after each renewal, and what the renewal added."""
    service = RenewalUpliftService(app.database, app.audit)
    rows = service.rows(
        from_date=from_date.date(), to_date=to_date.date(), property_code=property_code
    )
    if by_tenant_flag:
        tenants = uplift_by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, uplift_by_tenant_csv(tenants), unit="tenants")
        body = table(
            ["tenant", "renewals", "flat", "added", "uplift %"],
            [
                [
                    item.tenant,
                    str(item.renewals),
                    str(item.flat),
                    money_column(item.uplift_cents),
                    f"{item.uplift_bp / 100:.1f}",
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode, tenants, body or "nothing renewed in the window"
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, uplift_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "renewals", "before", "after", "added", "uplift %"],
            [
                [
                    item.property_code,
                    str(item.renewals),
                    money_column(item.rent_before_cents),
                    money_column(item.rent_after_cents),
                    money_column(item.uplift_cents),
                    f"{item.uplift_bp / 100:.1f}",
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "renewals": item.renewals,
                    "rent_before_cents": item.rent_before_cents,
                    "rent_after_cents": item.rent_after_cents,
                    "uplift_cents": item.uplift_cents,
                    "uplift_bp": item.uplift_bp,
                }
                for item in totals
            ],
            body or "no renewal was exercised in this window",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, renewal_uplift_csv(rows), unit="renewals")
    count, added, yearly, flat = service.totals(rows)
    body = table(
        ["exercised", "lease", "successor", "tenant", "property", "before", "after", "uplift"],
        [
            [
                row.exercised_on.isoformat(),
                row.lease_code,
                row.successor_code or "missing",
                row.tenant,
                row.property_code,
                money_column(row.rent_before_cents),
                money_column(row.rent_after_cents),
                f"{money_column(row.uplift_cents)} ({row.uplift_bp / 100:.2f}%)",
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(
            body,
            f"{count} renewal(s)  {money_column(added)} a month"
            f"  {money_column(yearly)} a year  {flat} at flat rent",
        )
    payload = {
        "renewals": [
            {
                **asdict(row),
                "uplift_cents": row.uplift_cents,
                "uplift_bp": row.uplift_bp,
                "is_flat": row.is_flat,
            }
            for row in rows
        ],
        "monthly_uplift_cents": added,
        "yearly_uplift_cents": yearly,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "no renewal was exercised here")


GROUPS = ()
