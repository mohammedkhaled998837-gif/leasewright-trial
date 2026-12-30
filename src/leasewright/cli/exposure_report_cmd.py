"""The exposure report: what each tenant owes once the deposit and the guarantee are counted.

Its own module rather than another command on `report_cmd`, which is already past the size where
the next report belongs somewhere else.
"""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import (
    exposure_by_band_csv,
    exposure_cover_csv,
    exposure_csv,
    exposure_totals_csv,
)
from leasewright.service.exposure import ExposureService
from leasewright.service.exposure import by_cover as exposure_by_cover


@report_group.command("exposure")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option(
    "--by-property",
    is_flag=True,
    help="Add the exposure up per property instead of listing every tenant.",
)
@click.option(
    "--by-cover",
    "by_cover_flag",
    is_flag=True,
    help="Add the exposure up by what covers it, the tenants with nothing first.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the tenants by how much of what they owe is uncovered.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_exposure(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    by_property: bool,
    by_band_flag: bool,
    by_cover_flag: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What tenants owe after the deposit and the guarantee, which is ours to lose."""
    service = ExposureService(app.database, app.audit)
    rows = service.exposure(as_of=app.day_of(as_of), property_code=property_code)
    if by_cover_flag:
        groups = exposure_by_cover(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, exposure_cover_csv(groups), unit="kinds")
        body = table(
            ["cover", "tenants", "outstanding", "uncovered"],
            [
                [
                    item.cover,
                    str(item.tenants),
                    money_column(item.outstanding_cents),
                    money_column(item.uncovered_cents),
                ]
                for item in groups
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, groups, body or "no tenant owes anything")
    if by_band_flag:
        bands = service.by_band(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, exposure_by_band_csv(bands), unit="bands")
        body = table(
            ["band", "tenants", "uncovered"],
            [[item.band, str(item.tenants), money_column(item.uncovered_cents)] for item in bands],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "no tenant owes anything")
    if by_property:
        totals = service.totals(rows)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, exposure_totals_csv(totals), unit="properties")
        body = table(
            ["property", "tenants", "outstanding", "uncovered"],
            [
                [
                    total.property_code,
                    str(total.tenants),
                    money_column(total.outstanding_cents),
                    money_column(total.uncovered_cents),
                ]
                for total in totals
            ],
        )
        uncovered = sum(total.uncovered_cents for total in totals)
        answer = section(body, f"uncovered {money_column(uncovered)}")
        return EXIT_ANSWERED, choose(
            app.json_mode, {"totals": totals, "uncovered_cents": uncovered}, answer
        )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, exposure_csv(rows), unit="tenants")
    body = table(
        ["tenant", "property", "leases", "outstanding", "deposit", "guarantee", "uncovered"],
        [
            [
                row.tenant,
                row.property_code,
                str(row.leases),
                money_column(row.outstanding_cents),
                money_column(row.deposit_held_cents),
                "uncapped" if row.uncapped_guarantee else money_column(row.guarantee_cents),
                money_column(row.uncovered_cents),
            ]
            for row in rows
        ],
    )
    if rows:
        uncovered = sum(row.uncovered_cents for row in rows)
        body = section(body, f"uncovered {money_column(uncovered)}")
    return EXIT_ANSWERED, choose(app.json_mode, rows, body or "no tenant owes anything")


GROUPS = ()
