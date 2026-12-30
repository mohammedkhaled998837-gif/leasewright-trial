"""The deposit each lease agreed to beside the deposit actually held."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    deposit_gap_by_band_csv,
    deposit_gap_by_property_csv,
    deposit_gap_by_tenant_csv,
    deposit_gap_csv,
)
from leasewright.service.deposit_gap import DepositGapService, by_band, by_property, by_tenant


@report_group.command("deposit-gap")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option("--short-only", is_flag=True, help="Only the leases holding less than they agreed.")
@click.option(
    "--by-property",
    "by_property_flag",
    is_flag=True,
    help="State the gap per property instead of lease by lease.",
)
@click.option(
    "--by-tenant",
    "by_tenant_flag",
    is_flag=True,
    help="State the gap per tenant instead of lease by lease.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the leases by how far their deposit falls short instead of listing them.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_deposit_gap(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    short_only: bool,
    by_property_flag: bool,
    by_tenant_flag: bool,
    by_band_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Which leases hold less deposit than their own terms ask for."""
    service = DepositGapService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if short_only:
        rows = [row for row in rows if row.is_short]
    if by_band_flag:
        bands = by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, deposit_gap_by_band_csv(bands), unit="bands")
        body = table(
            ["band", "leases", "gap"],
            [[item.band, str(item.leases), money_column(item.gap_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "every deposit is covered")
    if by_tenant_flag:
        tenants = by_tenant(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, deposit_gap_by_tenant_csv(tenants), unit="tenants"
            )
        body = table(
            ["tenant", "leases", "agreed", "held", "gap"],
            [
                [
                    item.tenant,
                    str(item.leases),
                    money_column(item.agreed_cents),
                    money_column(item.held_cents),
                    money_column(item.gap_cents),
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
                    "agreed_cents": item.agreed_cents,
                    "held_cents": item.held_cents,
                    "gap_cents": item.gap_cents,
                }
                for item in tenants
            ],
            body or "no lease holds a deposit on this day",
        )
    if by_property_flag:
        totals = by_property(rows)
        if csv_path is not None:
            return write_sheet_answer(
                app, csv_path, deposit_gap_by_property_csv(totals), unit="properties"
            )
        body = table(
            ["property", "leases", "agreed", "held", "gap", "short"],
            [
                [
                    item.property_code,
                    str(item.leases),
                    money_column(item.agreed_cents),
                    money_column(item.held_cents),
                    money_column(item.gap_cents),
                    str(item.short_leases),
                ]
                for item in totals
            ],
        )
        return EXIT_ANSWERED, choose(
            app.json_mode,
            [
                {
                    "property_code": item.property_code,
                    "leases": item.leases,
                    "agreed_cents": item.agreed_cents,
                    "held_cents": item.held_cents,
                    "gap_cents": item.gap_cents,
                    "short_leases": item.short_leases,
                }
                for item in totals
            ],
            body or "no lease holds a deposit on this day",
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, deposit_gap_csv(rows), unit="leases")
    agreed, held, short = service.totals(rows)
    body = table(
        ["lease", "tenant", "property", "agreed", "held", "gap", "held %"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                money_column(row.agreed_cents),
                money_column(row.held_cents),
                money_column(row.gap_cents),
                f"{row.held_bp / 100:.1f}%",
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(
            body,
            f"{len(rows)} lease(s)  agreed {money_column(agreed)}"
            f"  held {money_column(held)}  {short} short of their terms",
        )
    payload = {
        "leases": [
            {**asdict(row), "gap_cents": row.gap_cents, "held_bp": row.held_bp} for row in rows
        ],
        "agreed_cents": agreed,
        "held_cents": held,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "no lease states a deposit")


GROUPS = ()
