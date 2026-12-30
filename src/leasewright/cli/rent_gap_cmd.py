"""The rent gap: where a lease sits against the rent its unit asks today.

Its own module rather than another command on `report_cmd`, which is already past the size where
the next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    rent_gap_by_band_csv,
    rent_gap_by_tenant_csv,
    rent_gap_csv,
    rent_gap_totals_csv,
)
from leasewright.service.rent_gap import RentGapService
from leasewright.service.rent_gap import by_band as by_band_rows
from leasewright.service.rent_gap import by_tenant as by_tenant_rows


@report_group.command("rent-gap")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--under-market-only",
    is_flag=True,
    help="Only the leases below the rent their unit asks, which are the ones to reopen.",
)
@click.option(
    "--by-band",
    "by_band",
    is_flag=True,
    help="Band the leases by how far under the asking rent they sit.",
)
@click.option(
    "--by-property",
    is_flag=True,
    help="Add the gap up per property instead of listing every lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant",
    is_flag=True,
    help="Add the gap up per tenant instead of listing every lease.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_rent_gap(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    under_market_only: bool,
    by_property: bool,
    by_tenant: bool,
    by_band: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What each lease brings in against the rent its unit asks today."""
    service = RentGapService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if under_market_only:
        rows = [row for row in rows if row.gap_cents > 0]
    if by_band:
        bands = by_band_rows(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, rent_gap_by_band_csv(bands), unit="bands")
        body = table(
            ["band", "leases", "a month"],
            [[item.band, str(item.leases), money_column(item.gap_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "nothing is running")
    if by_tenant:
        tenants = by_tenant_rows(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, rent_gap_by_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "leases", "rent", "market rent", "gap", "under %"],
            [
                [
                    item.tenant,
                    str(item.leases),
                    money_column(item.rent_cents),
                    money_column(item.market_rent_cents),
                    money_column(item.gap_cents),
                    f"{item.gap_bp / 100:.1f}",
                ]
                for item in tenants
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "tenant": item.tenant,
                    "leases": item.leases,
                    "rent_cents": item.rent_cents,
                    "market_rent_cents": item.market_rent_cents,
                    "gap_cents": item.gap_cents,
                    "gap_bp": item.gap_bp,
                }
                for item in tenants
            ],
            body or "no lease is running on this day",
        )
    if by_property:
        totals = service.totals(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, rent_gap_totals_csv(totals), unit="properties")
        body = table(
            ["property", "leases", "rent", "market rent", "gap", "under market"],
            [
                [
                    total.property_code,
                    str(total.leases),
                    money_column(total.rent_cents),
                    money_column(total.market_rent_cents),
                    money_column(total.gap_cents),
                    str(total.under_market),
                ]
                for total in totals
            ],
        )
        gap = sum(total.gap_cents for total in totals)
        answer = section(body, f"gap to market  {money_column(gap)}")
        return EXIT_ANSWERED, choose(app.json_mode, {"totals": totals, "gap_cents": gap}, answer)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, rent_gap_csv(rows), unit="leases")
    body = table(
        ["lease", "tenant", "property", "unit", "rent", "market", "gap", "gap %"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.unit_code,
                money_column(row.rent_cents),
                money_column(row.market_rent_cents),
                money_column(row.gap_cents),
                f"{row.gap_bp / 100:.1f}",
            ]
            for row in rows
        ],
    )
    if rows:
        gap = sum(row.gap_cents for row in rows)
        body = section(body, f"gap to market  {money_column(gap)}")
    payload = [{**asdict(row), "gap_cents": row.gap_cents, "gap_bp": row.gap_bp} for row in rows]
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "nothing is running")


GROUPS = ()
